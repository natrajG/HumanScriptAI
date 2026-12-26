"""Academic literature search clients. All results come from real APIs; nothing is synthesized."""

from __future__ import annotations

import asyncio
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.services.cache import cached_json

log = get_logger(__name__)

_TAG = re.compile(r"<[^>]+>")


def clean(text: str | None) -> str | None:
    if not text:
        return None
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text))).strip() or None


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    d = doi.strip().lower()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", d)
    return d or None


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


@dataclass
class PaperRecord:
    provider: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    url: str | None = None
    pdf_url: str | None = None
    external_id: str | None = None
    citation_count: int | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    publisher: str | None = None
    entry_type: str = "article"

    def to_dict(self) -> dict:
        return asdict(self)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=settings.academic_http_timeout_s,
        headers={"User-Agent": f"HumanScriptAI/0.1 (mailto:{settings.contact_email})"},
        follow_redirects=True,
    )


def _openalex_abstract(inv: dict | None) -> str | None:
    if not inv:
        return None
    positions: list[tuple[int, str]] = [(p, w) for w, ps in inv.items() for p in ps]
    return " ".join(w for _, w in sorted(positions))


def _crossref_record(item: dict) -> PaperRecord:
    authors = [
        " ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "")
        for a in item.get("author", [])
    ]
    year = None
    for key in ("published-print", "published-online", "issued"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            year = int(parts[0][0])
            break
    ctype = item.get("type", "")
    return PaperRecord(
        provider="crossref",
        title=clean((item.get("title") or [""])[0]) or "",
        authors=[a for a in authors if a],
        year=year,
        venue=(item.get("container-title") or [None])[0],
        doi=normalize_doi(item.get("DOI")),
        abstract=clean(item.get("abstract")),
        url=item.get("URL"),
        external_id=item.get("DOI"),
        citation_count=item.get("is-referenced-by-count"),
        volume=item.get("volume"),
        issue=item.get("issue"),
        pages=item.get("page"),
        publisher=item.get("publisher"),
        entry_type="inproceedings" if "proceedings" in ctype else ("book" if "book" in ctype else "article"),
    )


async def search_crossref(query: str, limit: int = 10, year_from: int | None = None,
                          year_to: int | None = None) -> list[PaperRecord]:
    dates = [f"from-pub-date:{year_from}-01-01"] if year_from else []
    if year_to:
        dates.append(f"until-pub-date:{year_to}-12-31")
    async with _client() as c:
        r = await c.get("https://api.crossref.org/works", params={
            "query.bibliographic": query, "rows": limit,
            **({"filter": ",".join(dates)} if dates else {}),
            "select": "DOI,title,author,issued,published-print,published-online,container-title,abstract,URL,"
                      "is-referenced-by-count,volume,issue,page,publisher,type",
            "mailto": settings.contact_email,
        })
        r.raise_for_status()
        return [_crossref_record(i) for i in r.json()["message"]["items"] if i.get("title")]


def _openalex_headers() -> dict[str, str]:
    key = (settings.openalex_api_key or "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def _openalex_record(w: dict) -> PaperRecord:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    biblio = w.get("biblio") or {}
    pages = "-".join(p for p in (biblio.get("first_page"), biblio.get("last_page")) if p) or None
    return PaperRecord(
        provider="openalex",
        title=clean(w.get("display_name") or w.get("title")) or "",
        authors=[a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author")],
        year=w.get("publication_year"),
        venue=src.get("display_name"),
        doi=normalize_doi(w.get("doi")),
        abstract=_openalex_abstract(w.get("abstract_inverted_index")),
        url=loc.get("landing_page_url") or w.get("id"),
        pdf_url=(w.get("open_access") or {}).get("oa_url"),
        external_id=w.get("id"),
        citation_count=w.get("cited_by_count"),
        volume=biblio.get("volume"), issue=biblio.get("issue"), pages=pages,
        entry_type="inproceedings" if src.get("type") == "conference" else "article",
    )


async def search_openalex(query: str, limit: int = 10, year_from: int | None = None,
                          year_to: int | None = None) -> list[PaperRecord]:
    dates = [f"from_publication_date:{year_from}-01-01"] if year_from else []
    if year_to:
        dates.append(f"to_publication_date:{year_to}-12-31")
    async with _client() as c:
        r = await c.get("https://api.openalex.org/works", headers=_openalex_headers(), params={
            "search": query, "per-page": limit, "mailto": settings.contact_email,
            **({"filter": ",".join(dates)} if dates else {}),
        })
        r.raise_for_status()
        return [_openalex_record(w) for w in r.json().get("results", []) if w.get("display_name")]


async def search_semantic_scholar(query: str, limit: int = 10, year_from: int | None = None,
                                  year_to: int | None = None) -> list[PaperRecord]:
    headers = {"x-api-key": settings.semantic_scholar_api_key} if settings.semantic_scholar_api_key else {}
    async with _client() as c:
        r = await c.get("https://api.semanticscholar.org/graph/v1/paper/search", headers=headers, params={
            "query": query, "limit": limit,
            **({"year": f"{year_from or ''}-{year_to or ''}"} if year_from or year_to else {}),
            "fields": "title,authors,year,venue,abstract,externalIds,url,citationCount,openAccessPdf",
        })
        r.raise_for_status()
        out = []
        for p in r.json().get("data", []):
            if not p.get("title"):
                continue
            out.append(PaperRecord(
                provider="semantic_scholar", title=p["title"],
                authors=[a["name"] for a in p.get("authors", [])], year=p.get("year"), venue=p.get("venue") or None,
                doi=normalize_doi((p.get("externalIds") or {}).get("DOI")), abstract=p.get("abstract"),
                url=p.get("url"), pdf_url=(p.get("openAccessPdf") or {}).get("url"), external_id=p.get("paperId"),
                citation_count=p.get("citationCount"),
            ))
        return out


_ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


async def search_arxiv(query: str, limit: int = 10, year_from: int | None = None,
                       year_to: int | None = None) -> list[PaperRecord]:
    term = f"all:{query}"
    if year_from or year_to:
        term = f"({term}) AND submittedDate:[{year_from or 1000}01010000 TO {year_to or 9999}12312359]"
    async with _client() as c:
        r = await c.get("https://export.arxiv.org/api/query", params={
            "search_query": term, "max_results": limit, "sortBy": "relevance",
        })
        r.raise_for_status()
    root = ET.fromstring(r.text)
    out = []
    for e in root.findall("a:entry", _ATOM):
        arxiv_id = (e.findtext("a:id", "", _ATOM) or "").rsplit("/abs/", 1)[-1]
        pdf = next((lk.get("href") for lk in e.findall("a:link", _ATOM) if lk.get("title") == "pdf"), None)
        doi = e.findtext("arxiv:doi", None, _ATOM)
        published = e.findtext("a:published", "", _ATOM)
        out.append(PaperRecord(
            provider="arxiv", title=clean(e.findtext("a:title", "", _ATOM)) or "",
            authors=[a.findtext("a:name", "", _ATOM) for a in e.findall("a:author", _ATOM)],
            year=int(published[:4]) if published[:4].isdigit() else None,
            venue=e.findtext("arxiv:journal_ref", None, _ATOM) or "arXiv preprint",
            doi=normalize_doi(doi) or f"10.48550/arxiv.{arxiv_id.split('v')[0]}".lower(),
            abstract=clean(e.findtext("a:summary", "", _ATOM)),
            url=f"https://arxiv.org/abs/{arxiv_id}", pdf_url=pdf, external_id=arxiv_id, entry_type="misc",
        ))
    return out


async def search_pubmed(query: str, limit: int = 10, year_from: int | None = None,
                        year_to: int | None = None) -> list[PaperRecord]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    if year_from or year_to:
        query = f"({query}) AND ({year_from or 1000}:{year_to or 9999}[dp])"
    async with _client() as c:
        r = await c.get(f"{base}/esearch.fcgi", params={"db": "pubmed", "term": query, "retmax": limit,
                                                        "retmode": "json", "email": settings.contact_email})
        r.raise_for_status()
        ids = r.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        r = await c.get(f"{base}/efetch.fcgi", params={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"})
        r.raise_for_status()
    root = ET.fromstring(r.text)
    out = []
    for art in root.findall(".//PubmedArticle"):
        pmid = art.findtext(".//PMID")
        title = "".join(art.find(".//ArticleTitle").itertext()) if art.find(".//ArticleTitle") is not None else ""
        abstract = " ".join("".join(a.itertext()) for a in art.findall(".//AbstractText")) or None
        authors = [
            " ".join(x for x in (a.findtext("ForeName"), a.findtext("LastName")) if x)
            for a in art.findall(".//Author") if a.findtext("LastName")
        ]
        year = art.findtext(".//JournalIssue/PubDate/Year")
        doi = next((i.text for i in art.findall(".//ArticleId") if i.get("IdType") == "doi"), None)
        out.append(PaperRecord(
            provider="pubmed", title=clean(title) or "", authors=authors,
            year=int(year) if year and year.isdigit() else None, venue=art.findtext(".//Journal/Title"),
            doi=normalize_doi(doi), abstract=clean(abstract),
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", external_id=pmid,
            volume=art.findtext(".//JournalIssue/Volume"), issue=art.findtext(".//JournalIssue/Issue"),
            pages=art.findtext(".//MedlinePgn"),
        ))
    return out


SEARCHERS = {
    "openalex": search_openalex,
    "crossref": search_crossref,
    "semantic_scholar": search_semantic_scholar,
    "arxiv": search_arxiv,
    "pubmed": search_pubmed,
}


def default_providers_for(domain: str) -> list[str]:
    d = domain.lower()
    providers = ["openalex", "crossref"]
    if settings.semantic_scholar_api_key:
        providers.append("semantic_scholar")
    if any(k in d for k in ("medic", "health", "bio", "clinic", "pharma", "neuro", "genom")):
        providers.append("pubmed")
    if any(k in d for k in ("comput", "software", "ai", "machine", "data", "physics", "math", "engineer", "network")):
        providers.append("arxiv")
    return providers


def year_matches(year: int | None, year_from: int | None, year_to: int | None) -> bool:
    if year is None:
        return year_from is None and year_to is None
    return (year_from is None or year >= year_from) and (year_to is None or year <= year_to)


async def federated_search(query: str, providers: list[str], per_provider: int = 8,
                           year_from: int | None = None, year_to: int | None = None) -> dict:
    """Query providers concurrently, merge & dedupe by DOI / normalized title. Errors are reported, not hidden."""
    async def run(name: str):
        key = f"search:{name}:{per_provider}:{year_from}:{year_to}:{query.lower()}"
        try:
            data = await cached_json(key, 3600, lambda: _as_dicts(
                SEARCHERS[name](query, per_provider, year_from, year_to)))
            return name, [PaperRecord(**d) for d in data], None
        except Exception as e:  # noqa: BLE001 - provider failures are surfaced to the user
            log.warning("academic_search_failed", provider=name, error=str(e)[:200])
            return name, [], f"Search failed ({type(e).__name__})"

    results = await asyncio.gather(*(run(p) for p in providers))
    merged: dict[str, PaperRecord] = {}
    unknown: dict[str, PaperRecord] = {}
    counts = {}
    errors: dict[str, str] = {}
    for name, records, err in results:
        if err:
            errors[name] = err
        counts[name] = {"returned": len(records), "matched": 0, "undated": 0}
        for rec in records:
            key = rec.doi or normalize_title(rec.title) or rec.title.strip().casefold()
            if not key:
                continue
            if not isinstance(rec.year, int) or not 1000 <= rec.year <= 9999:
                rec.year = None
                counts[name]["undated"] += 1
            if not year_matches(rec.year, year_from, year_to):
                if rec.year is None:
                    unknown.setdefault(key, rec)
                continue
            counts[name]["matched"] += 1
            if key in merged:
                merged[key] = merge_records(merged[key], rec)
            else:
                merged[key] = rec
    return {"records": list(merged.values()), "errors": errors, "counts": counts,
            "undated": [r for key, r in unknown.items() if key not in merged]}


async def _as_dicts(coro) -> list[dict]:
    return [r.to_dict() for r in await coro]


def merge_records(a: PaperRecord, b: PaperRecord) -> PaperRecord:
    """Fill missing fields of `a` from `b` (prefer richer metadata, never overwrite)."""
    for f in ("abstract", "doi", "venue", "year", "url", "pdf_url", "volume", "issue", "pages", "publisher"):
        if not getattr(a, f) and getattr(b, f):
            setattr(a, f, getattr(b, f))
    if not a.authors and b.authors:
        a.authors = b.authors
    if (b.citation_count or 0) > (a.citation_count or 0):
        a.citation_count = b.citation_count
    return a


async def fetch_by_doi(doi: str) -> PaperRecord | None:
    """Authoritative metadata lookup used for DOI verification (Crossref, then OpenAlex)."""
    doi = normalize_doi(doi) or ""
    if not doi:
        return None
    async with _client() as c:
        try:
            r = await c.get(f"https://api.crossref.org/works/{doi}")
            if r.status_code == 200:
                return _crossref_record(r.json()["message"])
        except httpx.HTTPError as e:
            log.warning("crossref_doi_failed", doi=doi, error=str(e))
        try:
            r = await c.get(f"https://api.openalex.org/works/doi:{doi}", headers=_openalex_headers())
            if r.status_code == 200:
                return _openalex_record(r.json())
        except httpx.HTTPError as e:
            log.warning("openalex_doi_failed", doi=doi, error=str(e))
    return None
