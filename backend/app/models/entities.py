"""Normalized PostgreSQL schema for HumanScriptAI.

All tables use UUID primary keys, FK constraints with explicit ON DELETE behaviour,
timezone-aware timestamps and indexes on the hot query paths.
"""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.models.base import Base, Timestamps, UUIDPk

FK_UUID = UUID(as_uuid=True)


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # user | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    affiliation: Mapped[str | None] = mapped_column(String(300))
    orcid: Mapped[str | None] = mapped_column(String(40))
    # Explicit opt-in. Never use user documents for model training unless True.
    training_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class RefreshToken(UUIDPk, Base):
    __tablename__ = "refresh_tokens"
    user_id: Mapped[uuid.UUID] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family_id: Mapped[uuid.UUID] = mapped_column(FK_UUID, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Subscription(UUIDPk, Timestamps, Base):
    __tablename__ = "subscriptions"
    user_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    plan: Mapped[str] = mapped_column(String(20), default="free")  # free | pro | team
    status: Mapped[str] = mapped_column(String(20), default="active")
    monthly_token_quota: Mapped[int] = mapped_column(BigInteger, default=settings.default_monthly_token_quota)
    paid_tokens_used: Mapped[int] = mapped_column(BigInteger, default=0)
    local_tokens_used: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd_period: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_used: Mapped[bool] = mapped_column(Boolean, default=False)


class PricingPlan(UUIDPk, Timestamps, Base):
    __tablename__ = "pricing_plans"
    __table_args__ = (
        UniqueConstraint("plan_key", name="uq_pricing_plans_plan_key"),
        Index("ix_pricing_plans_active_order", "is_active", "sort_order"),
    )
    plan_key: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(String(300))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    monthly_price_usd: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False), default=0)
    yearly_price_usd: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False))
    monthly_word_limit: Mapped[int] = mapped_column(Integer, default=0)
    per_input_word_limit: Mapped[int] = mapped_column(Integer, default=0)
    features: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class BillingPayment(UUIDPk, Timestamps, Base):
    __tablename__ = "billing_payments"
    __table_args__ = (
        UniqueConstraint("provider_order_id", name="uq_billing_payments_provider_order_id"),
        UniqueConstraint("provider_payment_id", name="uq_billing_payments_provider_payment_id"),
        Index("ix_billing_payments_user_created", "user_id", "created_at"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("subscriptions.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(20), default="razorpay")
    plan_key: Mapped[str] = mapped_column(String(30))
    billing_cycle: Mapped[str] = mapped_column(String(10), default="monthly")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    amount_usd: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False), default=0)
    amount_minor: Mapped[int] = mapped_column(Integer, default=0)
    # Currency/amount actually charged via the gateway (e.g. INR, when the USD plan price
    # is converted for an India-settlement-only Razorpay account) and the live USD->INR
    # rate used for that conversion, kept for audit/reconciliation.
    charge_currency: Mapped[str] = mapped_column(String(3), default="USD")
    amount_charged: Mapped[float] = mapped_column(Numeric(12, 2, asdecimal=False), default=0)
    fx_rate_usd_to_inr: Mapped[float] = mapped_column(Numeric(10, 4, asdecimal=False), default=1)
    status: Mapped[str] = mapped_column(String(20), default="created", index=True)  # created|paid|failed
    provider_order_id: Mapped[str] = mapped_column(String(80))
    provider_payment_id: Mapped[str | None] = mapped_column(String(80))
    provider_signature: Mapped[str | None] = mapped_column(String(255))
    provider_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class ResearchProject(UUIDPk, Timestamps, Base):
    __tablename__ = "research_projects"
    owner_id: Mapped[uuid.UUID] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    domain: Mapped[str] = mapped_column(String(200))
    topic: Mapped[str] = mapped_column(Text)
    venue: Mapped[str | None] = mapped_column(String(300))
    paper_type: Mapped[str] = mapped_column(String(50), default="conference")
    thesis_profile: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    target_word_count: Mapped[int] = mapped_column(Integer, default=6000)
    citation_style: Mapped[str] = mapped_column(String(20), default="ieee")
    template: Mapped[str] = mapped_column(String(30), default="ieee")
    objectives: Mapped[list[str]] = mapped_column(JSONB, default=list)
    research_questions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    problem_statement: Mapped[str | None] = mapped_column(Text)
    keywords: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Author voice settings: formality, technical_depth, sentence_complexity, paragraph_length,
    # preferred_terms, avoid_terms, style_notes, learned (from consented samples)
    voice_profile: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    research_gaps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    literature_matrix: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    allow_paid_models: Mapped[bool] = mapped_column(Boolean, default=False)

    sections: Mapped[list["ResearchSection"]] = relationship(
        back_populates="project", order_by="ResearchSection.position", cascade="all, delete-orphan"
    )
    authors: Mapped[list["ProjectAuthor"]] = relationship(
        back_populates="project", order_by="ProjectAuthor.position", cascade="all, delete-orphan"
    )


class ProjectAuthor(UUIDPk, Timestamps, Base):
    __tablename__ = "project_authors"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_authors_project_user"),)
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    affiliation: Mapped[str | None] = mapped_column(String(300))
    orcid: Mapped[str | None] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(20), default="editor")  # owner | editor | reviewer | viewer
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_corresponding: Mapped[bool] = mapped_column(Boolean, default=False)

    project: Mapped[ResearchProject] = relationship(back_populates="authors")


class ResearchSource(UUIDPk, Timestamps, Base):
    __tablename__ = "research_sources"
    __table_args__ = (
        Index("ix_research_sources_project_doi", "project_id", "doi", unique=True,
              postgresql_where="doi IS NOT NULL"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(30))  # crossref|openalex|semantic_scholar|arxiv|pubmed|upload
    external_id: Mapped[str | None] = mapped_column(String(200))
    doi: Mapped[str | None] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    year: Mapped[int | None] = mapped_column(Integer)
    venue: Mapped[str | None] = mapped_column(String(500))
    abstract: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    pdf_url: Mapped[str | None] = mapped_column(Text)
    citation_count: Mapped[int | None] = mapped_column(Integer)
    relevance_score: Mapped[float | None] = mapped_column(Float)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    # Literature analysis (LLM-extracted from abstract/full text; never invented)
    themes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    analysis: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.embedding_dim))


class SourceDocument(UUIDPk, Timestamps, Base):
    __tablename__ = "source_documents"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sources.id", ondelete="SET NULL"), index=True
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|ready|failed
    page_count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(String(20), default="evidence", server_default="evidence")
    outline_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Author's own prior paper used ONLY as a style reference, with explicit permission.
    is_style_reference: Mapped[bool] = mapped_column(Boolean, default=False)
    style_consent: Mapped[bool] = mapped_column(Boolean, default=False)


class SourceChunk(UUIDPk, Base):
    __tablename__ = "source_chunks"
    __table_args__ = (
        Index("ix_source_chunks_embedding", "embedding", postgresql_using="hnsw",
              postgresql_with={"m": 16, "ef_construction": 64},
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("source_documents.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sources.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.embedding_dim))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SourceSet(UUIDPk, Timestamps, Base):
    """Named collection or immutable source selection for a conversation."""
    __tablename__ = "source_sets"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    kind: Mapped[str] = mapped_column(String(20))
    source_ids: Mapped[list[str]] = mapped_column(JSONB)


class SourceMessage(UUIDPk, Timestamps, Base):
    """One question/answer pair. Saving it as a note retains the original evidence."""
    __tablename__ = "source_messages"
    thread_id: Mapped[uuid.UUID] = mapped_column(FK_UUID, ForeignKey("source_sets.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(30))
    question: Mapped[str] = mapped_column(Text)
    claims: Mapped[list[dict]] = mapped_column(JSONB)
    note_ids: Mapped[list[str]] = mapped_column(JSONB)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ResearchSection(UUIDPk, Timestamps, Base):
    __tablename__ = "research_sections"
    __table_args__ = (Index("ix_research_sections_project_position", "project_id", "position"),)
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE")
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("research_sections.id"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer, default=0)
    guidance: Mapped[str | None] = mapped_column(Text)  # outline bullet points / author notes
    author_notes: Mapped[str | None] = mapped_column(Text)  # author-supplied facts/results
    content_html: Mapped[str] = mapped_column(Text, default="")
    content_text: Mapped[str] = mapped_column(Text, default="")
    word_target: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="empty")  # empty|drafting|drafted|approved
    origin: Mapped[str] = mapped_column(String(20), default="author")  # author|ai_drafted|ai_edited|mixed
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))

    project: Mapped[ResearchProject] = relationship(back_populates="sections")


class SectionVersion(UUIDPk, Base):
    __tablename__ = "section_versions"
    __table_args__ = (UniqueConstraint("section_id", "version", name="uq_section_versions_section_version"),)
    section_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    content_html: Mapped[str] = mapped_column(Text)
    content_text: Mapped[str] = mapped_column(Text)
    change_source: Mapped[str] = mapped_column(String(30))  # author|ai_generate|ai_edit|restore
    action: Mapped[str | None] = mapped_column(String(40))
    summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    ai_log_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("ai_generation_logs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Reference(UUIDPk, Timestamps, Base):
    __tablename__ = "references"
    __table_args__ = (
        UniqueConstraint("project_id", "cite_key", name="uq_references_project_cite_key"),
        Index("ix_references_project_doi", "project_id", "doi"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sources.id", ondelete="SET NULL")
    )
    cite_key: Mapped[str] = mapped_column(String(120))
    entry_type: Mapped[str] = mapped_column(String(30), default="article")
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    year: Mapped[int | None] = mapped_column(Integer)
    venue: Mapped[str | None] = mapped_column(String(500))
    volume: Mapped[str | None] = mapped_column(String(50))
    issue: Mapped[str | None] = mapped_column(String(50))
    pages: Mapped[str | None] = mapped_column(String(50))
    publisher: Mapped[str | None] = mapped_column(String(300))
    doi: Mapped[str | None] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(Text)
    # unverified | verified | mismatch | not_found | suspicious
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified", index=True)
    verification_details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Citation(UUIDPk, Base):
    __tablename__ = "citations"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE"), index=True
    )
    reference_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("references.id", ondelete="CASCADE"), index=True
    )
    claim_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("evidence_claims.id", ondelete="SET NULL")
    )
    context_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvidenceClaim(UUIDPk, Timestamps, Base):
    __tablename__ = "evidence_claims"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE"), index=True
    )
    claim_text: Mapped[str] = mapped_column(Text)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("references.id", ondelete="SET NULL")
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sources.id", ondelete="SET NULL")
    )
    source_passage: Mapped[str | None] = mapped_column(Text)
    locator: Mapped[str | None] = mapped_column(Text)  # DOI or URL
    # unsupported | supported | partially_supported | contradicted | needs_review | author_verified
    status: Mapped[str] = mapped_column(String(30), default="needs_review", index=True)
    support_score: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)


class WritingReview(UUIDPk, Base):
    __tablename__ = "writing_reviews"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))  # writing|technical|methodology|statistical|citation|full_qa
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    issues: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AIGenerationLog(UUIDPk, Base):
    __tablename__ = "ai_generation_logs"
    __table_args__ = (Index("ix_ai_generation_logs_user_created", "user_id", "created_at"),)
    user_id: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="SET NULL")
    )
    agent: Mapped[str] = mapped_column(String(60))
    task: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(120))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="success")
    error: Mapped[str | None] = mapped_column(Text)
    # drafted | edited | reviewed | suggested | extracted
    contribution_type: Mapped[str] = mapped_column(String(20), default="suggested")
    author_decision: Mapped[str | None] = mapped_column(String(20))  # accepted | rejected | modified
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectComment(UUIDPk, Timestamps, Base):
    __tablename__ = "project_comments"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("project_comments.id", ondelete="CASCADE")
    )
    body: Mapped[str] = mapped_column(Text)
    quote: Mapped[str | None] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class ManuscriptAsset(UUIDPk, Timestamps, Base):
    __tablename__ = "manuscript_assets"
    __table_args__ = (UniqueConstraint("asset_id", "version", name="uq_manuscript_asset_version"),)
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(FK_UUID)
    version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    storage_key: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))


class DocumentExport(UUIDPk, Timestamps, Base):
    __tablename__ = "document_exports"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    format: Mapped[str] = mapped_column(String(20))  # docx|pdf|latex|bibtex|markdown
    template: Mapped[str] = mapped_column(String(30))
    package_revision: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    storage_key: Mapped[str | None] = mapped_column(String(500))
    filename: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)


class AgentRun(UUIDPk, Timestamps, Base):
    __tablename__ = "agent_runs"
    project_id: Mapped[uuid.UUID] = mapped_column(
        FK_UUID, ForeignKey("research_projects.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(FK_UUID, ForeignKey("users.id", ondelete="SET NULL"))
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("research_sections.id", ondelete="CASCADE")
    )
    workflow: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    progress: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(UUIDPk, Base):
    __tablename__ = "audit_logs"
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        FK_UUID, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(80))
    resource_type: Mapped[str | None] = mapped_column(String(60))
    resource_id: Mapped[str | None] = mapped_column(String(60))
    ip: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
