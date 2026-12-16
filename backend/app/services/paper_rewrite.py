"""Full-paper rewrite: parse an uploaded paper into sections, rewrite each section chunk-by-chunk in natural,
human-sounding academic prose (meaning, numbers and citations preserved) and export the rewritten paper.

Job state lives in Redis (JSON) so the API can poll it while a Celery worker does the rewriting.
"""

from __future__ import annotations

import html
import json
import re
import statistics
import time
import uuid
from dataclasses import dataclass, field

from app.agents import prompts
from app.core.logging import get_logger
from app.services.cache import get_redis
from app.services.documents import PageText
from app.services.llm.base import LLMError, LLMRequest, Message

log = get_logger(__name__)

JOB_TTL_S = 7 * 24 * 3600
CHUNK_WORDS = 320
MAX_WORDS = 15000

_ROMAN = r"(?:X{0,3})(?:IX|IV|V?I{0,3})"
_TOP_HEADING = re.compile(rf"^(?:(?P<roman>{_ROMAN})\.|(?P<num>\d{{1,2}})\.?)\s+(?P<title>[A-Z][^\n]{{2,80}})$")
_NAMED = re.compile(r"^(abstract|introduction|related work|background|literature review|methods?|methodology|"
                    r"materials and methods|results|results and discussion|discussion|conclusions?|"
                    r"conclusion and future work|acknowledge?ments?|references|bibliography|appendix)\s*:?$", re.I)
_SUB_HEADING = re.compile(r"^(?:[A-H]\.|\d{1,2}\.\d{1,2}\.?)\s+[A-Z][^\n]{2,80}$")
_INLINE_LEAD = re.compile(r"^(Abstract|Index Terms|Keywords)\s*[\u2014\u2013:-]\s*(.*)$", re.I)
_KEEP_VERBATIM = re.compile(r"^(references|bibliography|acknowledge?ments?|appendix)", re.I)
_CITE_RE = re.compile(r"\[@[^\]]+\]|\[\d+(?:\s*[,\u2013-]\s*\d+)*\]")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

HUMANIZE_GOALS = {
    "light": "Lightly polish the passage: fix awkward phrasing, improve flow and transitions, keep most sentences.",
    "full": "Rewrite the passage fully in your own words as a careful human academic author would: vary sentence "
            "length and openings, prefer concrete verbs, use natural transitions, and avoid formulaic or "
            "repetitive phrasing (e.g. overused 'moreover', 'furthermore', 'delve', 'in conclusion'). No two "
            "sentences may start with the same first two words. Do not open sentences with meta-commentary "
            "about the document itself (e.g. 'This paper', 'This system', 'This study', 'Notably,', "
            "'Consequently,') — lead with the concrete subject instead. Split sentences over 40 words at a "
            "natural clause boundary rather than leaving them long.",
}


@dataclass
class ParsedSection:
    heading: str
    paragraphs: list[str]
    verbatim: bool = False


@dataclass
class ParsedPaper:
    title: str
    author_lines: list[str]
    keywords: str
    sections: list[ParsedSection] = field(default_factory=list)


def _is_heading(line: str) -> str | None:
    s = line.strip()
    if len(s) > 90 or s.endswith((".", ",", ";")):
        return None
    m = _TOP_HEADING.match(s)
    if m and (m.group("roman") or m.group("num")):
        title = m.group("title").strip()
        if len(title.split()) <= 10 and not re.search(r"\d{3,}", title):
            return s
    if _NAMED.match(s):
        return s
    return None


def _reflow(lines: list[str]) -> list[str]:
    """Join PDF lines into paragraphs. A paragraph ends after a short line that ends a sentence."""
    lines = [ln.strip() for ln in lines]
    lines = [ln for ln in lines if ln and not re.fullmatch(r"\d{1,3}", ln)]
    if not lines:
        return []
    lengths = [len(ln) for ln in lines if len(ln) > 20]
    typical = statistics.median(lengths) if lengths else 60
    paras: list[str] = []
    cur = ""
    for ln in lines:
        if _SUB_HEADING.match(ln) and len(ln) < 80 and not ln.endswith("."):
            if cur:
                paras.append(cur)
            paras.append("### " + ln)
            cur = ""
            continue
        cur = f"{cur} {ln}".strip() if cur else ln
        if ln.endswith((".", "?", "!", ":")) and len(ln) < 0.72 * typical:
            paras.append(cur)
            cur = ""
    if cur:
        paras.append(cur)
    return [re.sub(r"\s+", " ", p).strip() for p in paras if p.strip()]


def parse_paper(pages: list[PageText]) -> ParsedPaper:
    raw = "\n".join(p.text for p in pages)
    lines = [ln.rstrip() for ln in raw.splitlines()]
    front: list[str] = []
    body: list[tuple[str, list[str]]] = []
    keywords = ""
    cur_head: str | None = None
    cur: list[str] = []
    for ln in lines:
        s = ln.strip()
        lead = _INLINE_LEAD.match(s)
        if lead and lead.group(1).lower() in ("index terms", "keywords"):
            if cur_head is not None:
                body.append((cur_head, cur))
            cur_head, cur = "__keywords__", [lead.group(2)]
            continue
        if lead and lead.group(1).lower() == "abstract":
            if cur_head is not None:
                body.append((cur_head, cur))
            cur_head, cur = "Abstract", [lead.group(2)]
            continue
        head = _is_heading(s)
        if head:
            if cur_head is not None:
                body.append((cur_head, cur))
            cur_head, cur = head, []
            continue
        if cur_head is None:
            front.append(s)
        else:
            cur.append(ln)
    if cur_head is not None:
        body.append((cur_head, cur))

    front = [f for f in front if f]
    title_lines: list[str] = []
    author_lines: list[str] = []
    for i, f in enumerate(front):
        words = f.split()
        looks_like_name = (2 <= len(words) <= 5 and all(w[:1].isupper() for w in words)
                           and not re.search(r"\b(for|of|in|and|the|with|to|on)\b", f, re.I) and title_lines)
        if looks_like_name or _EMAIL_RE.search(f):
            author_lines = front[i:]
            break
        title_lines.append(f)
    title = " ".join(title_lines).strip() or "Rewritten paper"

    sections: list[ParsedSection] = []
    for head, content in body:
        if head == "__keywords__":
            keywords = " ".join(c.strip() for c in content if c.strip())
            continue
        paras = _reflow(content)
        if head.lower().startswith("abstract"):
            paras = [" ".join(p for p in paras if not p.startswith("### "))] if paras else []
        verbatim = bool(_KEEP_VERBATIM.match(re.sub(rf"^(?:{_ROMAN}\.|\d+\.?)\s+", "", head)))
        if verbatim and head.lower().startswith(("references", "bibliography")):
            paras = _split_references(content)
        sections.append(ParsedSection(heading=head, paragraphs=paras, verbatim=verbatim))
    if not sections:
        sections = [ParsedSection(heading="Text", paragraphs=_reflow(lines))]
    return ParsedPaper(title=title, author_lines=author_lines, keywords=keywords, sections=sections)


def _split_references(content: list[str]) -> list[str]:
    text = " ".join(c.strip() for c in content if c.strip())
    parts = re.split(r"\s(?=\[\d{1,3}\]\s)", " " + text)
    return [p.strip() for p in parts if p.strip()]


def chunk_paragraphs(paragraphs: list[str], max_words: int = CHUNK_WORDS) -> list[list[str]]:
    """Groups paragraphs into chunks of ~max_words; sub-headings stay attached to the following text."""
    chunks: list[list[str]] = []
    cur: list[str] = []
    n = 0
    for p in paragraphs:
        w = len(p.split())
        if cur and n + w > max_words and not cur[-1].startswith("### "):
            chunks.append(cur)
            cur, n = [], 0
        if w > max_words * 1.6 and not p.startswith("### "):
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", p)
            buf: list[str] = []
            for s in sentences:
                buf.append(s)
                if len(" ".join(buf).split()) >= max_words:
                    cur.append(" ".join(buf))
                    chunks.append(cur)
                    cur, buf, n = [], [], 0
            if buf:
                cur.append(" ".join(buf))
                n = len(" ".join(buf).split())
            continue
        cur.append(p)
        n += w
    if cur:
        chunks.append(cur)
    return chunks


# ------------------------------------------------------------------ job state

def _key(job_id: str) -> str:
    return f"rewrite:{job_id}"


async def save_job(job: dict) -> None:
    job["updated_at"] = time.time()
    await get_redis().set(_key(job["id"]), json.dumps(job), ex=JOB_TTL_S)


async def load_job(job_id: str) -> dict | None:
    raw = await get_redis().get(_key(job_id))
    return json.loads(raw) if raw else None


def new_job(user_id: uuid.UUID, filename: str, paper: ParsedPaper, mode: str) -> dict:
    sections = []
    total = 0
    for i, s in enumerate(paper.sections):
        chunks = [] if s.verbatim else chunk_paragraphs(s.paragraphs)
        total += len(chunks)
        sections.append({
            "index": i, "heading": s.heading, "verbatim": s.verbatim,
            "original": "\n\n".join(s.paragraphs),
            "chunks": [{"original": "\n\n".join(c), "rewritten": None, "status": "pending", "note": None}
                       for c in chunks],
            "rewritten": "\n\n".join(s.paragraphs) if s.verbatim else None,
            "status": "kept" if s.verbatim else "pending",
        })
    return {
        "id": uuid.uuid4().hex, "user_id": str(user_id), "filename": filename, "mode": mode,
        "title": paper.title, "author_lines": paper.author_lines, "keywords": paper.keywords,
        "status": "queued", "error": None, "models": [], "sections": sections,
        "progress": {"done": 0, "total": total}, "created_at": time.time(),
    }


def public_job(job: dict) -> dict:
    out = {k: v for k, v in job.items() if k != "user_id"}
    out["word_count"] = sum(len(s["original"].split()) for s in job["sections"])
    return out


# ------------------------------------------------------------------ rewriting

def _clean_output(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^(?:here(?:'s| is)[^\n]*:\s*\n)", "", text, flags=re.I)
    return text.strip().strip('"').strip()


def _lost(original: str, revised: str) -> tuple[list[str], list[str]]:
    lost_nums = sorted(set(_NUM_RE.findall(original)) - set(_NUM_RE.findall(revised)))
    lost_cites = sorted(set(_CITE_RE.findall(original)) - set(_CITE_RE.findall(revised)))
    return lost_nums, lost_cites


# How much of the already-rewritten part of a section to show as "don't repeat this" context for later chunks.
PRIOR_CONTEXT_WORDS = 400


def build_request(text: str, mode: str, strict_note: str | None = None, prior_context: str | None = None,
                  feedback: str | None = None) -> LLMRequest:
    user = (f"{prompts.voice_instructions(None)}\n\nTask: {HUMANIZE_GOALS.get(mode, HUMANIZE_GOALS['full'])}\n"
            "Hard rules: keep every citation marker such as [1], [2], [3]-[5] exactly as written and attached to "
            "the same claim; keep every number, unit, equation symbol and technical term; do not add facts; keep "
            "paragraph breaks; keep lines that start with '### ' unchanged (they are sub-headings).")
    if strict_note:
        user += f"\nYour previous attempt dropped these items, which MUST appear in the output: {strict_note}"
    if prior_context:
        user += ("\n\nEarlier text already written in this paper (do NOT repeat its claims or restate them "
                  f"in different words):\n\"\"\"\n{prior_context}\n\"\"\"")
    if feedback:
        user += ("\n\nIndependent reviewers scored the CURRENT version below and raised these specific points. "
                  "Revise to address every one of them without changing facts, numbers or citations:\n"
                  f"{feedback}")
    user += f"\n\nPASSAGE:\n\"\"\"\n{text}\n\"\"\"\n\nReturn only the rewritten passage."
    words = len(text.split())
    return LLMRequest(messages=[Message("system", prompts.REFINER), Message("user", user)], tier="standard",
                      temperature=0.55 if mode == "full" else 0.3, max_tokens=min(4096, int(words * 2.4) + 300),
                      task="paper_rewrite", prefer_paid=True)


async def rewrite_chunk(complete_fn, text: str, mode: str,
                        prior_context: str | None = None) -> tuple[str, str | None, str]:
    """Returns (text, note, model). Falls back to the original if numbers/citations cannot be preserved."""
    resp = await complete_fn(build_request(text, mode, prior_context=prior_context))
    revised = _clean_output(resp.text)
    model = f"{resp.provider}:{resp.model}"
    nums, cites = _lost(text, revised)
    if nums or cites:
        resp = await complete_fn(build_request(text, mode, ", ".join(cites + nums), prior_context=prior_context))
        revised = _clean_output(resp.text)
        model = f"{resp.provider}:{resp.model}"
        nums, cites = _lost(text, revised)
    if cites or len(nums) > 1 or len(revised.split()) < 0.4 * len(text.split()):
        return text, "Kept original: the rewrite would have dropped " + ", ".join(cites + nums or ["content"]), model
    if nums:
        return revised, f"Check number(s): {', '.join(nums)}", model
    return revised, None, model


def collect_review_feedback(sec: dict) -> list[str]:
    """De-duplicated issues/suggestions from the last multi-model quality review of a section."""
    q = sec.get("quality") or {}
    items: list[str] = []
    for r in q.get("reviewers", []) or []:
        if "error" in r:
            continue
        items.extend(r.get("issues") or [])
        items.extend(r.get("suggestions") or [])
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        key = it.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(it.strip())
    return out


async def improve_section(complete_fn, sec: dict, mode: str) -> tuple[str, str] | None:
    """Revise a section's current rewritten text using its own reviewers' feedback. Returns None if there is no
    actionable feedback, or if the revision would drop citations/numbers/content (original is kept untouched)."""
    feedback = collect_review_feedback(sec)
    if not feedback:
        return None
    text = sec["rewritten"] or sec["original"]
    resp = await complete_fn(build_request(text, mode, feedback="\n".join(f"- {f}" for f in feedback)))
    revised = _clean_output(resp.text)
    nums, cites = _lost(text, revised)
    if cites or len(nums) > 1 or len(revised.split()) < 0.5 * len(text.split()):
        return None
    return revised, f"{resp.provider}:{resp.model}"


async def validate_section(sessionmaker, job: dict, sec: dict, paid_ok: bool) -> None:
    from app.services.quality import rewrite_validation as rv

    providers = rv.reviewer_providers(paid_ok)
    if not providers:
        sec["quality"] = {"status": "disabled"}
    else:
        sec["quality"] = await rv.review_section(sessionmaker, uuid.UUID(job["user_id"]), sec["heading"],
                                                 sec["original"], sec["rewritten"] or sec["original"], providers)
    job["quality"] = rv.summarize(job["sections"])


async def validate_job(sessionmaker, job: dict, paid_ok: bool) -> None:
    """Independent multi-model review of every rewritten section (skips already reviewed ones on resume)."""
    targets = [s for s in job["sections"] if not s["verbatim"] and not s.get("quality")]
    if not targets:
        return
    job["status"] = "validating"
    job["validation_progress"] = {"done": 0, "total": len(targets)}
    await save_job(job)
    for sec in targets:
        try:
            await validate_section(sessionmaker, job, sec, paid_ok)
        except Exception as e:  # noqa: BLE001
            log.warning("rewrite_section_validation_failed", job_id=job["id"], error=str(e)[:200])
            sec["quality"] = {"status": "unavailable"}
        job["validation_progress"]["done"] += 1
        await save_job(job)


async def run_rewrite(sessionmaker, job_id: str) -> None:
    from app.models import User
    from app.services.ai import AIContext, _paid_allowed, complete

    job = await load_job(job_id)
    if job is None or job["status"] == "done":
        return
    job["status"] = "running"
    await save_job(job)
    user_id = uuid.UUID(job["user_id"])
    try:
        async with sessionmaker() as db:
            user = await db.get(User, user_id)
            if user is None:
                raise RuntimeError("User not found")
            ctx = AIContext(user_id=user_id, project_id=None, agent="academic_writer", task="paper_rewrite",
                            allow_paid=True)

            async def complete_fn(req: LLMRequest):
                resp, _entry = await complete(db, ctx, req)
                await db.commit()
                return resp

            prior_text = ""
            for sec in job["sections"]:
                if sec["verbatim"]:
                    continue
                sec["status"] = "running"
                await save_job(job)
                for ch in sec["chunks"]:
                    if ch["status"] == "done":
                        prior_text = (prior_text + "\n\n" + (ch["rewritten"] or ch["original"])).strip()
                        continue
                    prior_context = (" ".join(prior_text.split()[-PRIOR_CONTEXT_WORDS:]) if prior_text else None)
                    try:
                        text, note, model = await rewrite_chunk(complete_fn, ch["original"], job["mode"],
                                                                 prior_context)
                        ch.update(rewritten=text, note=note, status="done")
                        if model not in job["models"]:
                            job["models"].append(model)
                    except LLMError as e:
                        text = ch["original"]
                        ch.update(rewritten=text, note=f"Kept original: AI error ({str(e)[:120]})",
                                  status="done")
                    prior_text = (prior_text + "\n\n" + text).strip()
                    job["progress"]["done"] += 1
                    await save_job(job)
                sec["rewritten"] = "\n\n".join(c["rewritten"] or c["original"] for c in sec["chunks"])
                sec["status"] = "done"
                await save_job(job)
            paid_ok = await _paid_allowed(db, ctx)
        await validate_job(sessionmaker, job, paid_ok)
        job["status"] = "done"
    except Exception as e:  # noqa: BLE001
        log.exception("paper_rewrite_failed", job_id=job_id)
        job["status"] = "error"
        job["error"] = str(e)[:300]
    await save_job(job)


# ------------------------------------------------------------------ export

def _section_text(sec: dict, version: str) -> str:
    if version == "original":
        return sec["original"]
    if sec.get("rewritten"):
        return sec["rewritten"]
    return "\n\n".join((c.get("rewritten") or c["original"]) for c in sec.get("chunks", [])) or sec["original"]


def _blocks(job: dict, version: str) -> list[tuple[str, str]]:
    """Flattened document as (kind, text): title, author, h1, h2, p, ref."""
    out: list[tuple[str, str]] = [("title", job["title"])]
    out += [("author", ln) for ln in job.get("author_lines", [])]
    for s in job["sections"]:
        body = _section_text(s, version)
        is_abstract = s["heading"].lower() == "abstract"
        is_refs = s["verbatim"] and s["heading"].lower().lstrip("ivx0123456789. ").startswith(("references",
                                                                                                 "bibliography"))
        out.append(("h1", s["heading"]))
        for p in body.split("\n\n"):
            p = p.strip()
            if not p:
                continue
            if p.startswith("### "):
                out.append(("h2", p[4:]))
            else:
                out.append(("ref" if is_refs else "p", p))
        if is_abstract and job.get("keywords"):
            out.append(("kw", job["keywords"]))
    return out


def _to_docx(blocks: list[tuple[str, str]]) -> bytes:
    import io

    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(11)
    for kind, text in blocks:
        if kind == "title":
            p = d.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(text)
            r.bold = True
            r.font.size = Pt(18)
        elif kind == "author":
            p = d.add_paragraph(text)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif kind == "h1":
            d.add_heading(text, level=1)
        elif kind == "h2":
            d.add_heading(text, level=2)
        elif kind == "kw":
            p = d.add_paragraph()
            p.add_run("Index Terms\u2014").bold = True
            p.add_run(text).italic = True
        else:
            p = d.add_paragraph(text)
            if kind == "p":
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            else:
                p.paragraph_format.left_indent = Pt(18)
                p.paragraph_format.first_line_indent = Pt(-18)
                for r in p.runs:
                    r.font.size = Pt(9.5)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _to_pdf(blocks: list[tuple[str, str]]) -> bytes:
    import io

    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    ss = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Times-Bold", fontSize=17, leading=21),
        "author": ParagraphStyle("a", parent=ss["Normal"], fontName="Times-Roman", fontSize=10.5,
                                 alignment=TA_CENTER, leading=13),
        "h1": ParagraphStyle("h1", parent=ss["Heading2"], fontName="Times-Bold", fontSize=12.5, spaceBefore=10),
        "h2": ParagraphStyle("h2", parent=ss["Heading3"], fontName="Times-BoldItalic", fontSize=11, spaceBefore=6),
        "p": ParagraphStyle("p", parent=ss["Normal"], fontName="Times-Roman", fontSize=10.5, leading=14,
                            alignment=TA_JUSTIFY, spaceAfter=6),
        "kw": ParagraphStyle("kw", parent=ss["Normal"], fontName="Times-Italic", fontSize=10, spaceAfter=6),
        "ref": ParagraphStyle("r", parent=ss["Normal"], fontName="Times-Roman", fontSize=9, leading=11.5,
                              leftIndent=14, firstLineIndent=-14, spaceAfter=3),
    }
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm,
                            bottomMargin=20 * mm)
    story = []
    for kind, text in blocks:
        t = html.escape(text)
        if kind == "kw":
            t = "<b>Index Terms\u2014</b>" + t
        story.append(Paragraph(t, styles[kind]))
        if kind == "author" and blocks and text == next(x for k, x in reversed(blocks) if k == "author"):
            story.append(Spacer(1, 8))
    doc.build(story)
    return buf.getvalue()


def export_job(job: dict, fmt: str, version: str = "rewritten") -> tuple[bytes, str, str]:
    safe = re.sub(r"[^A-Za-z0-9]+", "_", job["title"]).strip("_")[:60] or "paper"
    name = f"{safe}_{'rewritten' if version == 'rewritten' else 'original'}"
    blocks = _blocks(job, version)
    if fmt == "docx":
        return (_to_docx(blocks), f"{name}.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if fmt == "pdf":
        return _to_pdf(blocks), f"{name}.pdf", "application/pdf"
    lines = []
    for kind, text in blocks:
        if kind in ("title", "h1"):
            lines += ["", text.upper() if kind == "title" else text, ""]
        elif kind == "h2":
            lines += ["", text]
        elif kind == "kw":
            lines += [f"Index Terms\u2014{text}", ""]
        else:
            lines += [text, ""] if kind != "author" else [text]
    return "\n".join(lines).strip().encode() + b"\n", f"{name}.txt", "text/plain; charset=utf-8"
