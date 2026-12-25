"""Batch embeddings (Ollama by default; OpenAI optional) and pgvector retrieval."""

from __future__ import annotations

import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import ResearchSource, SourceChunk, SourceDocument

log = get_logger(__name__)


class EmbeddingError(RuntimeError):
    pass


async def embed_texts(texts: list[str], batch_size: int = 32) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = [t[:6000] for t in texts[i : i + batch_size]]
        out.extend(await _embed_batch(batch))
    return out


async def _embed_batch(batch: list[str]) -> list[list[float]]:
    try:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                             json={"model": settings.ollama_embed_model, "input": batch})
            if r.status_code == 200:
                vecs = r.json()["embeddings"]
                if vecs and len(vecs[0]) == settings.embedding_dim:
                    return vecs
                raise EmbeddingError(f"Embedding dim mismatch: got {len(vecs[0]) if vecs else 0}")
            log.warning("ollama_embed_failed", status=r.status_code, body=r.text[:200])
    except httpx.HTTPError as e:
        log.warning("ollama_embed_unreachable", error=str(e))
    if settings.openai_api_key:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{settings.openai_base_url}/embeddings",
                             headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                             json={"model": "text-embedding-3-small", "input": batch,
                                   "dimensions": settings.embedding_dim})
            r.raise_for_status()
            return [d["embedding"] for d in r.json()["data"]]
    raise EmbeddingError("No embedding provider available")


async def retrieve_passages(db: AsyncSession, project_id: uuid.UUID, query: str, k: int = 8,
                            source_ids: set[uuid.UUID] | None = None) -> list[dict]:
    """Semantic retrieval over uploaded documents and source abstracts. Returns traceable passages."""
    if source_ids is not None and not source_ids:
        return []
    try:
        [qvec] = await embed_texts([query])
    except EmbeddingError:
        return []
    out: list[dict] = []
    chunks = select(SourceChunk, SourceChunk.embedding.cosine_distance(qvec).label("dist")).where(
        SourceChunk.project_id == project_id, SourceChunk.embedding.is_not(None))
    abstracts = select(ResearchSource, ResearchSource.embedding.cosine_distance(qvec).label("dist")).where(
        ResearchSource.project_id == project_id, ResearchSource.included.is_(True),
        ResearchSource.embedding.is_not(None), ResearchSource.abstract.is_not(None))
    if source_ids is not None:
        chunks = chunks.join(SourceDocument, SourceDocument.id == SourceChunk.document_id).where(
            SourceChunk.source_id.in_(source_ids), SourceDocument.source_id == SourceChunk.source_id,
            SourceDocument.project_id == project_id, SourceDocument.purpose == "evidence",
            SourceDocument.status == "ready")
        abstracts = abstracts.where(ResearchSource.id.in_(source_ids))
    rows = (await db.execute(chunks.order_by("dist").limit(k))).all()
    for chunk, dist in rows:
        out.append({"kind": "chunk", "source_id": str(chunk.source_id) if chunk.source_id else None,
                    "document_id": str(chunk.document_id) if chunk.document_id else None,
                    "index": chunk.chunk_index, "page": chunk.page, "text": chunk.text,
                    "score": round(1 - float(dist), 4)})
    srows = (await db.execute(abstracts.order_by("dist").limit(k))).all()
    for src, dist in srows:
        out.append({"kind": "abstract", "source_id": str(src.id), "document_id": None, "page": None,
                    "text": src.abstract, "score": round(1 - float(dist), 4)})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:k]
