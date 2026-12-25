"""Local exact word sequences, with offsets into the unchanged manuscript and source pages."""

import asyncio
import hashlib
import re
from uuid import UUID

from sqlalchemy import select

from app.models import ResearchSource, SourceDocument
from app.services import storage
from app.services.documents import extract_pages

VERSION = "local-overlap-v1"
WINDOW = 8
WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
MAX_EXAMPLES = 100


class ComparisonError(ValueError):
    """An actionable failure without source text or private storage details."""


async def available_documents(db, project_id, snapshot_source):
    stmt = select(SourceDocument).join(ResearchSource, SourceDocument.source_id == ResearchSource.id).where(
        SourceDocument.project_id == project_id, ResearchSource.project_id == project_id,
        ResearchSource.included.is_(True), SourceDocument.status == "ready",
        SourceDocument.purpose == "evidence", SourceDocument.is_style_reference.is_(False),
    ).order_by(SourceDocument.id)
    if snapshot_source.get("document_id"):
        stmt = stmt.where(SourceDocument.id != UUID(snapshot_source["document_id"]))
    return {str(doc.id): doc for doc in await db.scalars(stmt)}


def eligible_for_comparison(segments, config):
    kinds = {"prose"}
    if config["comparison"]["include_quotations"]:
        kinds.add("quotation")
    if config["comparison"]["include_references"]:
        kinds.add("reference")
    excluded = set(config["excluded_segments"])
    return [s for s in segments if s["kind"] in kinds and s["id"] not in excluded]


def _tokens(text, start=0, end=None):
    if end is None:
        end = len(text)
    return [(m.group().casefold(), m.start(), m.end()) for m in WORD.finditer(text, start, end)]


def _compare_source(manuscript, pages):
    index = {}
    source_words = 0
    for page in pages:
        tokens = _tokens(page.text)
        source_words += len(tokens)
        for i in range(len(tokens) - WINDOW + 1):
            key = tuple(t[0] for t in tokens[i:i + WINDOW])
            index.setdefault(key, (page, tokens, i))

    covered = set()
    examples = []
    count = 0
    for segment, words in manuscript:
        i = 0
        while i + WINDOW <= len(words):
            hit = index.get(tuple(t[0] for t in words[i:i + WINDOW]))
            if not hit:
                i += 1
                continue
            page, tokens, j = hit
            size = WINDOW
            while (i + size < len(words) and j + size < len(tokens)
                   and words[i + size][0] == tokens[j + size][0]):
                size += 1
            covered.update(t[1] for t in words[i:i + size])
            count += 1
            if len(examples) < MAX_EXAMPLES:
                start, end = tokens[j][1], tokens[j + size - 1][2]
                examples.append({
                    "segment_id": segment["id"], "start": words[i][1], "end": words[i + size - 1][2],
                    "page": segment["page"], "source_page": page.page, "source_start": start, "source_end": end,
                    "excerpt": page.text[start:end][:300], "words": size,
                })
            # Windows wholly inside this run are covered; a different passage may overlap its tail.
            i += size - WINDOW + 1
    return covered, {"source_words": source_words, "comparable": bool(index),
                     "passage_count": count, "matches": examples}


def compare(text, eligible, corpus):
    manuscript = [(s, _tokens(text, s["start"], s["end"])) for s in eligible]
    total = sum(len(tokens) for _, tokens in manuscript)
    usable = any(len(tokens) >= WINDOW for _, tokens in manuscript)
    sources, union = [], set()
    for document, pages in corpus:
        covered, detail = _compare_source(manuscript, pages)
        union.update(covered)
        sources.append({**document, **detail, "matched_words": len(covered),
                        "percent": round(100 * len(covered) / total, 2) if usable and detail["comparable"] else None})
    reason = None
    if not usable:
        reason = "No eligible manuscript segment has eight words."
    elif not any(s["comparable"] for s in sources):
        reason = "No selected source has eight extractable words on one page."
    return {
        "engine": "similarity", "status": "not_assessed" if reason else "assessed", "reason": reason,
        "eligible_words": total, "matched_words": len(union),
        "percent": None if reason else round(100 * len(union) / total, 2), "sources": sources,
        "limitations": [
            "Local overlap only, not a plagiarism verdict. No web search, paraphrase detection or citation judgment.",
            "Eight consecutive case-insensitive words within one manuscript segment and source page. "
            "Overall coverage counts each eligible word once. Source percentages can overlap.",
            "Up to 100 examples per file, excerpts up to 300 characters. Counts include all matches. "
            "Check extraction, quotation and bibliography boundaries manually.",
        ],
    }


async def run_comparison(sessionmaker, snapshot, eligible, config):
    async with sessionmaker() as db:
        available = await available_documents(db, snapshot.project_id, snapshot.source)
    corpus = []
    for document in config["comparison"]["documents"]:
        doc = available.get(document["id"])
        if not doc or doc.sha256 != document["sha256"]:
            raise ComparisonError("A comparison file is no longer available or included. Review the selection.")
        data = await storage.get_bytes(doc.storage_key)
        if hashlib.sha256(data).hexdigest() != doc.sha256:
            raise ComparisonError("A comparison file changed. Check the original before starting a new comparison.")
        pages = await asyncio.to_thread(extract_pages, data, doc.content_type, strict=True)
        if sum(len(p.text) for p in pages) > 200_000 or any("\x00" in p.text for p in pages):
            raise ComparisonError("Check comparison files for invalid text or more than 200,000 characters per file.")
        corpus.append((document, pages))
    return await asyncio.to_thread(compare, snapshot.text, eligible, corpus)
