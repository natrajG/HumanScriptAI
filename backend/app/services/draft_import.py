"""Non-generative project draft preview. Keep citation text separate from verified links."""

import io
import re
from html import escape

from docx import Document
from docx.table import Table

from app.schemas.api import DraftPreview, DraftSection
from app.services.documents import DOCX_TYPE, InvalidDocument

HEADING = re.compile(r"^(#{1,9})\s+(.+)$")
NUMBERED = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){0,8})\.?\s+(.+)$")
CHAPTER = re.compile(r"^chapter\s+(?:\d+|[ivxlcdm]+)\b[\s:.-]*(.*)$", re.I)
NAMED = re.compile(r"^(abstract|introduction|literature review|methods?|methodology|results|findings|"
                   r"discussion|conclusions?|references|bibliography|acknowledgements?|appendix(?: \w+)?)$", re.I)
CITATION = re.compile(r"\[(?:@\w|[0-9])[^]\n]{0,100}\]|\([^()\n]{0,80}\b(?:19|20)\d{2}[a-z]?[^()\n]{0,50}\)")
FIGURE = re.compile(r"^(?:fig(?:ure)?\.?\s+\d|!\[|\[Figure omitted)", re.I | re.M)


def _blocks(data: bytes, content_type: str, warnings: list[str]):
    if content_type != DOCX_TYPE:
        for line in data.decode("utf-8-sig").splitlines():
            yield line.strip(), None
        return
    doc = Document(io.BytesIO(data))
    warnings.append("Word formatting, headers, footers, notes and fields are not imported. Check the original.")
    body = doc.element.body
    if body.xpath(".//w:ins | .//w:del"):
        warnings.append("Tracked changes may omit text. Resolve changes in Word before importing.")
    if body.xpath(".//m:oMath | .//w:object | .//w:txbxContent"):
        warnings.append("Equations, embedded objects or text boxes may be missing.")
    if body.xpath(".//w:tbl"):
        warnings.append("Tables are converted to plain text rows.")
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                yield " | ".join(cell.text for cell in row.cells).strip(), 0
        else:
            style = re.fullmatch(r"Heading ([1-9])", block.style.name if block.style else "", re.I)
            yield block.text.strip(), int(style[1]) if style else None
        for _ in block._element.xpath(".//w:drawing | .//w:pict"):
            yield "[Figure omitted: restore from original DOCX]", 0


def _heading(line: str, level: int | None) -> tuple[str, int] | None:
    if level == 0 or len(line) > 300 or not line:
        return None
    if match := HEADING.fullmatch(line):
        level, line = len(match[1]), match[2].strip()
    if match := CHAPTER.fullmatch(line):
        return match[1].strip() or line, level or 1
    if match := NUMBERED.fullmatch(line):
        title = match[2].strip()
        if level or NAMED.fullmatch(title) or (
            "." in match[1] and title[:1].isupper() and len(title.split()) <= 12 and not title.endswith((".", "?", "!"))
        ):
            return title, level or match[1].count(".") + 1
    if level or NAMED.fullmatch(line):
        return line, level or 1
    return None


def preview_draft(data: bytes, content_type: str, thesis: bool) -> DraftPreview:
    warnings: list[str] = []
    sections: list[DraftSection] = []
    title, level = "Imported draft", 1
    lines: list[str] = []
    size = 0
    has_heading = False
    for line, style in _blocks(data, content_type, warnings):
        if not line:
            continue
        size += len(line) + 2
        if size > 2_000_000:
            raise InvalidDocument("Draft exceeds 2,000,000 characters. Split it into smaller files.")
        heading = _heading(line, style)
        if title.casefold() in ("references", "bibliography") and not style and NUMBERED.fullmatch(line):
            heading = None
        if not heading:
            lines.append(line)
            continue
        if lines or has_heading:
            sections.append(DraftSection(title=title, level=level, text="\n\n".join(lines)))
        if len(sections) >= 500:
            raise InvalidDocument("More than 500 sections detected. Split the draft into smaller files.")
        title, depth = heading
        level = min(depth, level + 1) if thesis and sections else 1
        lines = []
        has_heading = True
    if not lines and not has_heading:
        raise InvalidDocument("No readable draft text found")
    sections.append(DraftSection(title=title, level=level, text="\n\n".join(lines)))
    if not has_heading:
        warnings.append("No headings recognized. Split the text into sections before importing if needed.")
    text = "\n".join(s.text for s in sections)
    citations = list(dict.fromkeys(CITATION.findall(text)))
    figures = [line[:180] for line in text.splitlines() if FIGURE.match(line)]
    if len(citations) > 100 or len(figures) > 100:
        warnings.append("Only the first 100 citation markers and figure lines are listed. Review the full text.")
    return DraftPreview(sections=sections, citations=citations[:100], figures=figures[:100], warnings=warnings)


def draft_content(text: str) -> tuple[str, str | None]:
    html = "".join(f"<p>{escape(line, quote=False)}</p>" for line in text.splitlines() if line.strip())
    notes = []
    if CITATION.search(text):
        notes.append("Unresolved citations: verify and link imported references in the editor.")
    if FIGURE.search(text):
        notes.append("Check figures and captions against the original draft.")
    return html, "\n".join(notes) or None
