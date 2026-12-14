"""Reference formatting, BibTeX export, deduplication and verification against Crossref/OpenAlex."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Protocol

from app.services.academic.search import (
    PaperRecord,
    fetch_by_doi,
    normalize_doi,
    normalize_title,
    search_crossref,
    search_openalex,
)


class RefLike(Protocol):
    cite_key: str
    entry_type: str
    title: str
    authors: list[str]
    year: int | None
    venue: str | None
    volume: str | None
    issue: str | None
    pages: str | None
    publisher: str | None
    doi: str | None
    url: str | None


STYLES = ("ieee", "apa", "acm", "springer", "elsevier")


def _split_name(name: str) -> tuple[str, str]:
    name = name.strip()
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
        return first, last
    parts = name.split()
    if len(parts) == 1:
        return "", parts[0]
    particles = {"van", "von", "de", "da", "del", "der", "di", "la", "le"}
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in particles:
        i -= 1
    return " ".join(parts[:i]), " ".join(parts[i:])


def _initials(first: str, with_space: bool = True) -> str:
    out = []
    for p in re.split(r"[\s]+", first):
        if not p:
            continue
        sub = [f"{s[0]}." for s in p.split("-") if s]
        out.append("-".join(sub))
    return (" " if with_space else "").join(out)


def _ieee_author(n: str) -> str:
    f, l = _split_name(n)
    return f"{_initials(f)} {l}".strip()


def _apa_author(n: str) -> str:
    f, l = _split_name(n)
    return f"{l}, {_initials(f)}".strip(", ")


def _join(names: list[str], last_sep: str, sep: str = ", ") -> str:
    if len(names) <= 1:
        return "".join(names)
    if len(names) == 2:
        return f"{names[0]}{last_sep}{names[1]}"
    return sep.join(names[:-1]) + f",{last_sep}{names[-1]}"


def _doi_url(doi: str | None) -> str | None:
    return f"https://doi.org/{doi}" if doi else None


def format_reference(ref: RefLike, style: str, number: int | None = None) -> str:
    style = style.lower()
    year = str(ref.year) if ref.year else "n.d."
    title = ref.title.rstrip(".")
    if style in ("ieee", "elsevier"):
        names = [_ieee_author(a) for a in ref.authors]
        if len(names) > 6:
            names = names[:1] + ["et al."]
            auth = " ".join(names)
        else:
            auth = _join(names, " and ")
        parts = [f"{auth}," if auth else "", f"\u201c{title},\u201d"]
        if ref.venue:
            parts.append(f"{'in ' if ref.entry_type == 'inproceedings' else ''}{_italic(ref.venue)},")
        if ref.volume:
            parts.append(f"vol. {ref.volume},")
        if ref.issue:
            parts.append(f"no. {ref.issue},")
        if ref.pages:
            parts.append(f"pp. {ref.pages.replace('-', chr(0x2013))},")
        parts.append(f"{year}")
        s = " ".join(p for p in parts if p).rstrip(",") + "."
        if ref.doi:
            s += f" doi: {ref.doi}."
        elif ref.url:
            s += f" [Online]. Available: {ref.url}"
        return f"[{number}] {s}" if number is not None else s
    if style == "apa":
        names = [_apa_author(a) for a in ref.authors][:20]
        auth = _join(names, " & ") if names else ""
        s = f"{auth} ({year}). {title}."
        if ref.venue:
            s += f" {_italic(ref.venue)}"
            if ref.volume:
                s += f", {_italic(ref.volume)}"
            if ref.issue:
                s += f"({ref.issue})"
            if ref.pages:
                s += f", {ref.pages.replace('-', chr(0x2013))}"
            s += "."
        if ref.doi:
            s += f" {_doi_url(ref.doi)}"
        elif ref.url:
            s += f" {ref.url}"
        return s
    if style == "acm":
        names = [_join_name_full(a) for a in ref.authors]
        auth = _join(names, " and ")
        s = f"{auth}. {year}. {title}."
        if ref.venue:
            s += f" {'In ' if ref.entry_type == 'inproceedings' else ''}{_italic(ref.venue)}"
            if ref.volume:
                s += f" {ref.volume}"
            if ref.issue:
                s += f", {ref.issue}"
            s += f" ({year})" if ref.entry_type != "inproceedings" else ""
            if ref.pages:
                s += f", {ref.pages.replace('-', chr(0x2013))}"
            s += "."
        if ref.doi:
            s += f" {_doi_url(ref.doi)}"
        return f"[{number}] {s}" if number is not None else s
    if style == "springer":  # LNCS style
        names = []
        for a in ref.authors:
            f, l = _split_name(a)
            names.append(f"{l}, {_initials(f, with_space=False)}".strip(", "))
        auth = ", ".join(names)
        s = f"{auth}: {title}."
        if ref.venue:
            s += f" {'In: ' if ref.entry_type == 'inproceedings' else ''}{ref.venue}"
            if ref.volume:
                s += f" {ref.volume}"
            if ref.issue:
                s += f"({ref.issue})"
            if ref.pages:
                s += f", {ref.pages.replace('-', chr(0x2013))}"
        s += f" ({year})"
        if ref.doi:
            s += f". {_doi_url(ref.doi)}"
        return f"{number}. {s}" if number is not None else s
    raise ValueError(f"Unknown citation style: {style}")


def _join_name_full(a: str) -> str:
    f, l = _split_name(a)
    return f"{f} {l}".strip()


def _italic(s: str) -> str:
    return f"*{s}*"


def in_text_marker(style: str, number: int, ref: RefLike) -> str:
    if style in ("ieee", "acm", "springer", "elsevier"):
        return f"[{number}]"
    last = _split_name(ref.authors[0])[1] if ref.authors else (ref.title.split()[0] if ref.title else "Anon")
    if len(ref.authors) == 2:
        last = f"{last} & {_split_name(ref.authors[1])[1]}"
    elif len(ref.authors) > 2:
        last += " et al."
    return f"({last}, {ref.year or 'n.d.'})"


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def make_cite_key(authors: list[str], year: int | None, title: str, existing: set[str]) -> str:
    last = _ascii(_split_name(authors[0])[1]).lower() if authors else "anon"
    last = re.sub(r"[^a-z]", "", last) or "anon"
    word = next((w for w in normalize_title(title).split() if len(w) > 3), "work")
    base = f"{last}{year or ''}{word}"
    key, i = base, 0
    while key in existing:
        i += 1
        key = f"{base}{chr(96 + i) if i < 27 else i}"
    return key


_BIB_ESC = str.maketrans({"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_"})


def to_bibtex(ref: RefLike) -> str:
    etype = ref.entry_type if ref.entry_type in ("article", "inproceedings", "book", "misc") else "misc"
    fields = {
        "title": "{" + ref.title.translate(_BIB_ESC) + "}",
        "author": " and ".join(ref.authors).translate(_BIB_ESC),
        "year": str(ref.year) if ref.year else None,
        ("booktitle" if etype == "inproceedings" else "journal" if etype == "article" else "howpublished"):
            ref.venue.translate(_BIB_ESC) if ref.venue else None,
        "volume": ref.volume, "number": ref.issue, "pages": ref.pages.replace("-", "--") if ref.pages else None,
        "publisher": ref.publisher, "doi": ref.doi, "url": ref.url,
    }
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@{etype}{{{ref.cite_key},\n{body}\n}}"


def dedupe_key(title: str, doi: str | None) -> str:
    return normalize_doi(doi) or normalize_title(title)


# ---------------------------------------------------------------- verification


def title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_title(a), normalize_title(b)).ratio()


def _last_names(names: list[str]) -> set[str]:
    return {_ascii(_split_name(n)[1]).lower() for n in names if n}


@dataclass
class VerificationResult:
    status: str  # verified | mismatch | not_found | suspicious
    details: dict
    record: PaperRecord | None = None


async def verify_reference(title: str, authors: list[str], year: int | None, doi: str | None) -> VerificationResult:
    """Compare a reference against authoritative metadata. Never 'fixes' a reference silently."""
    checks: dict = {"checked_at": datetime.now(UTC).isoformat()}
    suspicious: list[str] = []
    if year and year > datetime.now(UTC).year + 1:
        suspicious.append("publication year is in the future")
    record: PaperRecord | None = None
    if doi:
        record = await fetch_by_doi(doi)
        checks["method"] = "doi"
        if record is None:
            checks["problems"] = ["DOI does not resolve in Crossref/OpenAlex"] + suspicious
            return VerificationResult("not_found", checks)
    else:
        checks["method"] = "title_search"
        candidates = (await search_crossref(title, 5)) + (await search_openalex(title, 5))
        best = max(candidates, key=lambda r: title_similarity(title, r.title), default=None)
        if best and title_similarity(title, best.title) >= 0.9:
            record = best
        else:
            checks["problems"] = ["No matching publication found by title"] + suspicious
            return VerificationResult("suspicious" if suspicious else "not_found", checks)

    sim = title_similarity(title, record.title)
    ours, theirs = _last_names(authors), _last_names(record.authors)
    author_overlap = len(ours & theirs) / len(ours) if ours else None
    year_ok = year is None or record.year is None or abs(year - record.year) <= 1
    checks.update(
        title_similarity=round(sim, 3), author_overlap=None if author_overlap is None else round(author_overlap, 3),
        year_match=year_ok, authoritative={"title": record.title, "authors": record.authors[:10],
                                           "year": record.year, "venue": record.venue, "doi": record.doi},
    )
    problems = list(suspicious)
    if sim < 0.85:
        problems.append("title does not match DOI metadata")
    if author_overlap is not None and author_overlap < 0.5:
        problems.append("author list does not match")
    if not year_ok:
        problems.append(f"year mismatch ({year} vs {record.year})")
    checks["problems"] = problems
    if not problems:
        return VerificationResult("verified", checks, record)
    if sim < 0.6 or (author_overlap is not None and author_overlap == 0):
        return VerificationResult("suspicious", checks, record)
    return VerificationResult("mismatch", checks, record)
