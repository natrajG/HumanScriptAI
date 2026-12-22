"""Test fixtures.

The LLM is replaced by a deterministic FakeProvider (tests only) so that agent workflows, routing,
logging and persistence are exercised without network calls. External academic APIs are mocked
with respx using realistic response shapes; no real HTTP leaves the test process.
"""

from __future__ import annotations

import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://hsai:hsai@localhost:55450/humanscriptai_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:56390/15")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-0123456789")
os.environ.setdefault("OLLAMA_BASE_URL", "http://ollama.test:11434")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("AI_RATE_LIMIT_PER_MINUTE", "100000")

import json  # noqa: E402
import re  # noqa: E402
import uuid  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import respx  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.llm.base import LLMProvider, LLMRequest, LLMResponse, StreamResult, Usage  # noqa: E402

# --------------------------------------------------------------------------- fake LLM


def _labels(req: LLMRequest) -> list[str]:
    body = "\n".join(m.content for m in req.messages)
    return sorted(set(re.findall(r"\[(S\d+)\]", body)), key=lambda s: int(s[1:])) or []


def fake_json(task: str, req: LLMRequest) -> dict:
    labels = _labels(req) or ["S1"]
    if task == "plan_queries":
        return {"queries": ["retrieval augmented generation evaluation", "hallucination in LLM QA"]}
    if task == "analyze_sources":
        body = req.messages[-1].content
        n = len(re.findall(r"^\[\d+\] ", body, re.M))
        return {"papers": [{"index": i, "themes": ["retrieval", "evaluation"], "problem": "Factual errors",
                            "methodology": "Benchmark study", "dataset": "not reported",
                            "findings": "Retrieval reduces errors", "limitations": "Small sample",
                            "relevance": "Directly relevant"} for i in range(n)]}
    if task == "synthesize_literature":
        return {"themes": [{"name": "Retrieval", "summary": "Retrieval grounding", "sources": ["S1"]}],
                "common_approaches": [{"approach": "Dense retrieval", "sources": ["S1"]}],
                "limitations": [{"limitation": "Limited evaluation", "sources": ["S2"]}],
                "gaps": [{"hypothesis": "Evaluation of citation faithfulness is under-explored",
                          "rationale": "Few studies measure it", "potential_contribution": "A benchmark",
                          "supporting_sources": ["S1"], "confidence": "medium"}]}
    if task == "plan_research":
        return {"problem_statement": "LLM answers lack verifiable grounding.",
                "objectives": ["Measure citation faithfulness"], "research_questions": ["How faithful are citations?"],
                "keywords": ["RAG", "faithfulness"], "contribution_hypotheses": ["A new metric"]}
    if task == "build_outline":
        return {"sections": [{"key": "introduction", "points": ["Motivation", "Contributions"],
                              "author_input_needed": ["Target application"]},
                             {"key": "methodology", "points": ["Pipeline"], "author_input_needed": []}]}
    if task.startswith("qa_"):
        prefix = {"qa_methodology": "M", "qa_statistical": "S", "qa_technical": "T", "qa_logic": "L"}[task]
        count = {"M": 7, "S": 5, "T": 5, "L": 5}[prefix]
        return {"items": [{"id": f"{prefix}{i}", "status": "met" if i % 2 else "not_met",
                           "evidence": "Section text", "suggestion": "Add detail"} for i in range(1, count + 1)]}
    if task == "claim_support":
        body = req.messages[-1].content
        n = max(1, len(re.findall(r"^\[\d+\] CLAIM:", body, re.M)))
        return {"results": [{"index": i, "support": "supported", "reason": "Abstract states it"} for i in range(n)]}
    if task == "section_review":
        return {"suggestions": [{"category": "clarity", "suggestion": "Define RAG on first use", "excerpt": "RAG"}]}
    if task == "technical_brief":
        return {"elements": ["retriever", "generator"], "missing": ["hyperparameters"]}
    if task == "technical_review":
        return {"issues": [{"issue": "Undefined symbol", "severity": "minor"}], "missing_details": ["batch size"],
                "summary": "Mostly consistent"}
    if task.startswith("rewrite_validation"):
        return {"score_overall": 84, "scores": {"clarity": 85, "flow": 82, "naturalness": 86, "voice_match": 89,
                                                "meaning_preserved": 90, "citation_integrity": 100,
                                                "academic_style": 84, "grammar": 91, "factual_consistency": 94},
                "verdict": "pass", "issues": ["Slightly formal"], "suggestions": ["Vary sentence length"]}
    if task == "citation_suggestions":
        return {"suggestions": [{"sentence": "Retrieval reduces hallucination.", "label": labels[0],
                                 "support": "supported", "reason": "Matches abstract"}]}
    return {}


def fake_text(req: LLMRequest) -> str:
    if req.task in ("academic_refine", "paper_rewrite"):
        src = req.messages[-1].content
        m = re.search(r'PASSAGE:\n"""\n(.*?)\n"""', src, re.S)
        return (m.group(1) if m else src).strip().replace("very ", "")
    lab = _labels(req)
    cite = f" [{lab[0]}]" if lab else ""
    return (f"Retrieval-augmented generation grounds model outputs in external documents{cite}. "
            "However, the faithfulness of generated citations remains insufficiently measured.\n\n"
            "This section outlines the motivation and the specific questions addressed in this work.")


class FakeProvider(LLMProvider):
    name = "ollama"
    is_local = True

    def __init__(self):
        self.calls: list[LLMRequest] = []

    def configured(self) -> bool:
        return True

    def model_for(self, tier):
        return f"fake-{tier}"

    async def complete(self, req: LLMRequest, model: str) -> LLMResponse:
        self.calls.append(req)
        out = json.dumps(fake_json(req.task, req)) if req.json_mode else fake_text(req)
        return LLMResponse(text=out, provider=self.name, model=model, usage=Usage(100, 50), latency_ms=5)

    async def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]:
        self.calls.append(req)
        for tok in re.findall(r"\S+\s*", fake_text(req)):
            result.text_parts.append(tok)
            yield tok
        result.usage = Usage(100, 50)

    async def health(self) -> bool:
        return True


# --------------------------------------------------------------------------- academic API fixtures

DOI_A = "10.1000/rag.2023.001"
DOI_B = "10.1000/halluc.2022.002"


def crossref_item(doi=DOI_A, title="Retrieval-Augmented Generation for Knowledge-Intensive NLP", year=2023):
    return {"DOI": doi, "title": [title], "author": [{"given": "Ada", "family": "Lovelace"},
                                                   {"given": "Alan", "family": "Turing"}],
            "issued": {"date-parts": [[year]]}, "container-title": ["Proc. Test Conf."],
            "abstract": "<jats:p>We show that retrieval reduces hallucination in question answering.</jats:p>",
            "URL": f"https://doi.org/{doi}", "is-referenced-by-count": 42, "type": "proceedings-article",
            "publisher": "TestPub", "page": "1-10"}


def openalex_work(doi=DOI_B, title="A Survey of Hallucination in Large Language Models", year=2022):
    return {"id": "https://openalex.org/W1", "display_name": title, "doi": f"https://doi.org/{doi}",
            "publication_year": year, "authorships": [{"author": {"display_name": "Grace Hopper"}}],
            "primary_location": {"source": {"display_name": "Journal of Tests", "type": "journal"},
                                 "landing_page_url": f"https://doi.org/{doi}"},
            "abstract_inverted_index": {"Hallucination": [0], "is": [1], "common": [2], "in": [3], "LLMs.": [4]},
            "cited_by_count": 10, "biblio": {"volume": "5", "issue": "2", "first_page": "11", "last_page": "20"}}


def install_http_mocks(router: respx.MockRouter) -> None:
    base = settings.ollama_base_url.rstrip("/")

    def embed(request: httpx.Request):
        inputs = json.loads(request.content)["input"]
        inputs = inputs if isinstance(inputs, list) else [inputs]
        vecs = []
        for t in inputs:
            h = abs(hash(t))
            vecs.append([((h >> (i % 60)) & 7) / 7.0 + 0.01 for i in range(settings.embedding_dim)])
        return httpx.Response(200, json={"embeddings": vecs})

    router.post(f"{base}/api/embed").mock(side_effect=embed)
    router.get(f"{base}/api/tags").mock(return_value=httpx.Response(200, json={"models": []}))
    router.get("https://api.crossref.org/works").mock(
        return_value=httpx.Response(200, json={"message": {"items": [crossref_item()]}}))
    router.get(f"https://api.crossref.org/works/{DOI_A}").mock(
        return_value=httpx.Response(200, json={"message": crossref_item()}))
    router.get(re.compile(r"https://api\.crossref\.org/works/10\..*")).mock(return_value=httpx.Response(404))
    router.get("https://api.openalex.org/works").mock(
        return_value=httpx.Response(200, json={"results": [openalex_work()]}))
    router.get(f"https://api.openalex.org/works/doi:{DOI_B}").mock(
        return_value=httpx.Response(200, json=openalex_work()))
    router.get(re.compile(r"https://api\.openalex\.org/works/doi:.*")).mock(return_value=httpx.Response(404))
    router.get("https://api.semanticscholar.org/graph/v1/paper/search").mock(
        return_value=httpx.Response(200, json={"data": [{
            "paperId": "abc", "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP",
            "authors": [{"name": "Ada Lovelace"}], "year": 2023, "venue": "Proc. Test Conf.",
            "abstract": "Retrieval reduces hallucination.", "externalIds": {"DOI": DOI_A},
            "url": "https://s2.test/abc", "citationCount": 40}]}))
    router.get(re.compile(r"https://api\.semanticscholar\.org/.*")).mock(return_value=httpx.Response(404))
    router.get("https://export.arxiv.org/api/query").mock(return_value=httpx.Response(
        200, text='<feed xmlns="http://www.w3.org/2005/Atom"></feed>'))
    router.get(re.compile(r"https://eutils\.ncbi\.nlm\.nih\.gov/.*")).mock(
        return_value=httpx.Response(200, json={"esearchresult": {"idlist": []}}))


# --------------------------------------------------------------------------- core fixtures


class MemoryStorage:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    async def put_bytes(self, key, data, content_type):
        self.objects[key] = data

    async def get_bytes(self, key):
        return self.objects[key]

    async def delete(self, key):
        self.objects.pop(key, None)


@pytest.fixture(scope="session")
async def engine():
    from app.models import Base

    eng = create_async_engine(settings.database_url, poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest.fixture
async def sessionmaker(engine):
    from app.models import Base

    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def db(sessionmaker):
    async with sessionmaker() as s:
        yield s


@pytest.fixture
def fake_llm():
    from app.services.llm.router import ModelRouter, set_router

    p = FakeProvider()
    set_router(ModelRouter(providers={"ollama": p}))
    yield p
    set_router(None)


@pytest.fixture
def http_mock():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        install_http_mocks(router)
        yield router


@pytest.fixture
def storage(monkeypatch):
    from app.services import storage as st

    mem = MemoryStorage()
    monkeypatch.setattr(st, "put_bytes", mem.put_bytes)
    monkeypatch.setattr(st, "get_bytes", mem.get_bytes)
    monkeypatch.setattr(st, "delete", mem.delete)
    return mem


@pytest.fixture
async def redis_clean():
    from redis.asyncio import Redis

    r = Redis.from_url(settings.redis_url)
    try:
        await r.flushdb()
    except Exception:  # noqa: BLE001 - rate limiting fails open without Redis
        pass
    finally:
        await r.aclose()


@pytest.fixture
async def client(sessionmaker, fake_llm, http_mock, storage, redis_clean) -> AsyncIterator[httpx.AsyncClient]:
    from app.core.db import get_db
    from app.main import app
    from app.services import jobs
    from app.services.dispatch import InlineDispatcher, set_dispatcher

    async def runner(kind: str, obj_id: uuid.UUID) -> None:
        if kind == "assessment":
            from app.services.assessment.jobs import run_assessment

            await run_assessment(sessionmaker, obj_id)
            return
        if kind == "workflow":
            await jobs.run_workflow(sessionmaker, obj_id)
            return
        if kind == "rewrite":
            from app.services.paper_rewrite import run_rewrite

            await run_rewrite(sessionmaker, obj_id)
            return
        async with sessionmaker() as s:
            if kind == "document":
                await jobs.process_document(s, obj_id)
            else:
                await jobs.run_export(s, obj_id)

    async def override_db():
        async with sessionmaker() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    app.state.sessionmaker = sessionmaker
    set_dispatcher(InlineDispatcher(runner))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def register(client: httpx.AsyncClient, email: str = "author@example.org", password: str = "Sup3rSecret!pw",
                   name: str = "Test Author") -> dict:
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": name})
    assert r.status_code == 201, r.text
    tok = r.json()
    return {"Authorization": f"Bearer {tok['access_token']}", "_refresh": tok["refresh_token"]}


def hdr(h: dict) -> dict:
    return {k: v for k, v in h.items() if not k.startswith("_")}


@pytest.fixture
async def auth(client) -> dict:
    return hdr(await register(client))


PROJECT = {
    "title": "Measuring Citation Faithfulness in RAG",
    "domain": "Computer Science",
    "topic": "Evaluating whether citations produced by retrieval-augmented LLMs support the claims made.",
    "venue": "IEEE Test Conference",
    "target_word_count": 4000,
    "citation_style": "ieee",
    "template": "ieee",
    "objectives": ["Define a faithfulness metric"],
    "authors": [{"name": "Test Author", "affiliation": "Test University", "email": "author@example.org",
                 "is_corresponding": True}],
}


@pytest.fixture
async def project(client, auth) -> dict:
    r = await client.post("/api/v1/projects", json=PROJECT, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()
