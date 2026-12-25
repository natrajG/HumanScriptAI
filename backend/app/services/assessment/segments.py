"""Conservative segmentation. All offsets refer to the unchanged extracted snapshot."""

import re
from collections import Counter

from app.services.documents import PageText
from app.services.quality.metrics import words

HEADINGS = re.compile(
    r"^(?:#{1,6}\s*)?(?:(?:[IVX]+|\d+(?:\.\d+)*)[.)]?\s+)?"
    r"(abstract|introduction|background|related work|literature review|methods?|methodology|"
    r"results?|discussion(?: and limitations)?|conclusions?(?: and future work)?|references|"
    r"bibliography|acknowledg\w*|appendix|keywords|limitations|ethical statements?)\s*[:.]?$",
    re.I,
)
SENTENCE = re.compile(r"\S.*?(?:[.!?](?=\s|$)|$)", re.S)


def segment_pages(
    pages: list[PageText], *, manuscript_roles: dict[int, str] | None = None
) -> tuple[str, list[dict], list[str]]:
    text = "\n\n".join(p.text for p in pages)
    segments: list[dict] = []
    repeated = Counter(line.strip() for p in pages for line in p.text.splitlines() if 0 < len(line.strip()) < 100)
    section, references, fenced, offset = "", False, False, 0
    for page in pages:
        role = (manuscript_roles or {}).get(page.page)
        if role:
            references, fenced = role == "references", False
        # Split lines as well as paragraphs to avoid swallowing headings into prose in extracted PDFs.
        for m in re.finditer(r"[^\n]+(?:\n(?!\s*\n|#{1,6}\s)[^\n]+)*", page.text):
            for line in re.finditer(r"[^\n]+", m.group()):
                raw = line.group()
                start = offset + m.start() + line.start() + len(raw) - len(raw.lstrip())
                chunk = raw.strip()
                if not chunk:
                    continue
                end = start + len(chunk)
                kind = "prose"
                match = HEADINGS.fullmatch(chunk)
                if role and start == offset:
                    section = chunk.removeprefix("## ")
                    kind = "heading"
                elif role == "references":
                    kind = "reference"
                elif match:
                    section = match.group(1)
                    references = section.lower() in ("references", "bibliography")
                    kind = "heading"
                elif chunk.startswith("```"):
                    fenced = not fenced
                    kind = "code"
                elif fenced or re.match(r"(?:def |class |import |SELECT |function |//|[{};]\s*$)", chunk):
                    kind = "code"
                elif references:
                    kind = "reference"
                elif (
                    chunk.startswith((">", '"', "\u201c"))
                    or chunk.endswith(('"', "\u201d"))
                    or re.search(r'"[^"\n]{2,}"|\u201c[^\u201d]{2,}\u201d', chunk)
                ):
                    kind = "quotation"
                elif "|" in chunk or "\t" in raw or re.match(r"^(?:Table|Figure)\s+\d", chunk, re.I):
                    kind = "table_or_caption"
                elif re.search(r"\\(?:begin|frac|sum|int)|\$\$|[=∑∫]", chunk):
                    kind = "equation"
                elif len(pages) > 1 and repeated[chunk] >= len(pages) and len(words(chunk)) < 18:
                    kind = "boilerplate"
                elif len(words(chunk)) < 8 and not re.search(r"[.!?]$", chunk):
                    kind = "heading"
                # Join wrapped prose only inside the same paragraph/page, never across blank lines.
                prev = segments[-1] if segments else None
                if (
                    kind == "prose"
                    and prev
                    and prev["kind"] == "prose"
                    and prev["page"] == page.page
                    and text[prev["end"] : start].count("\n") == 1
                    and prev["section"] == section
                ):
                    prev["end"] = end
                else:
                    segments.append(
                        {
                            "id": f"p{len(segments) + 1}",
                            "start": start,
                            "end": end,
                            "page": page.page,
                            "section": section,
                            "kind": kind,
                            "word_count": len(words(chunk)),
                        }
                    )
        offset += len(page.text) + 2
    for seg in segments:
        seg["word_count"] = len(words(text[seg["start"] : seg["end"]]))
        seg["sentences"] = []
        if seg["kind"] != "prose":
            continue
        for m in SENTENCE.finditer(text[seg["start"] : seg["end"]]):
            raw = m.group()
            start = seg["start"] + m.start() + len(raw) - len(raw.lstrip())
            end = seg["start"] + m.end() - len(raw) + len(raw.rstrip())
            if end > start:
                seg["sentences"].append({"start": start, "end": end})
    warnings = [
        "Locations refer to extracted text, not PDF coordinates. Review extraction and exclusions before analysis.",
        "Automatic exclusion is conservative, not exhaustive: manually exclude missed quotations, tables and formulas.",
        "DOCX page numbers are unavailable; footnotes, images and text boxes may not be extracted. "
        "Scanned PDFs are not supported. Correct uncertain extraction by starting a new pasted-text input.",
    ]
    return text, segments, warnings


def eligible_segments(segments: list[dict], excluded: list[str]) -> list[dict]:
    return [s for s in segments if s["kind"] == "prose" and s["id"] not in excluded]
