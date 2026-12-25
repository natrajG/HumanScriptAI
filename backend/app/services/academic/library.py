"""Project-only discovery uses included library metadata, never an external search fallback."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import defer

from app.models import ResearchSource


def library_matches(project_id: UUID, queries: list[str], year_from: int | None, year_to: int | None):
    source = ResearchSource
    stmt = select(source).options(defer(source.embedding)).where(
        source.project_id == project_id, source.included.is_(True))
    if queries:
        stmt = stmt.where(or_(*(column.icontains(query, autoescape=True)
                                for query in queries for column in (source.title, source.abstract, source.doi))))
    if year_from:
        stmt = stmt.where(source.year >= year_from)
    if year_to:
        stmt = stmt.where(source.year <= year_to)
    return stmt.order_by(source.relevance_score.desc().nulls_last(), source.id)
