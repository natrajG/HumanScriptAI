"""API contracts (Pydantic v2)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CitationStyle = Literal["ieee", "apa", "acm", "springer", "elsevier"]
TemplateKey = Literal["ieee", "acm", "springer", "elsevier", "apa", "general", "thesis"]
PaperType = Literal["conference", "journal", "workshop", "review", "thesis_chapter", "thesis"]
ProjectRole = Literal["owner", "editor", "reviewer", "viewer"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


_AUTH_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+$")


def _validate_auth_email(value: str) -> str:
    email = value.strip().lower()
    if not _AUTH_EMAIL_RE.match(email):
        raise ValueError("Invalid email address")
    local, domain = email.rsplit("@", 1)
    if not local or not domain:
        raise ValueError("Invalid email address")
    return email


# ---------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _validate_auth_email(v)

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        if not (any(c.isdigit() for c in v) and any(c.isalpha() for c in v)):
            raise ValueError("Password must contain letters and digits")
        return v


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _validate_auth_email(v)


class ForgotPasswordIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _validate_auth_email(v)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=2000)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong(cls, v: str) -> str:
        if not (any(c.isdigit() for c in v) and any(c.isalpha() for c in v)):
            raise ValueError("Password must contain letters and digits")
        return v


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    affiliation: str | None
    orcid: str | None
    training_consent: bool
    preferences: dict[str, Any]
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    affiliation: str | None = Field(None, max_length=300)
    orcid: str | None = Field(None, max_length=40)
    training_consent: bool | None = None
    preferences: dict[str, Any] | None = None


# ---------------------------------------------------------------- projects
class AuthorIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    affiliation: str | None = Field(None, max_length=300)
    orcid: str | None = Field(None, max_length=40)
    role: ProjectRole = "editor"
    is_corresponding: bool = False

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_auth_email(v)


class AuthorUpdate(BaseModel):
    name: str | None = None
    affiliation: str | None = None
    orcid: str | None = None
    role: ProjectRole | None = None
    position: int | None = None
    is_corresponding: bool | None = None


class AuthorOut(ORM):
    id: uuid.UUID
    user_id: uuid.UUID | None
    name: str
    email: str | None
    affiliation: str | None
    orcid: str | None
    role: str
    position: int
    is_corresponding: bool


class VoiceProfile(BaseModel):
    formality: Literal["formal", "semi-formal"] | None = "formal"
    technical_depth: Literal["introductory", "intermediate", "expert"] | None = "intermediate"
    sentence_complexity: Literal["simple", "moderate", "complex"] | None = "moderate"
    paragraph_length: Literal["short", "medium", "long"] | None = "medium"
    person: Literal["first_plural", "third", "first_singular"] | None = "first_plural"
    writing_style: str | None = None
    preferred_terms: list[str] = []
    avoid_terms: list[str] = []
    style_notes: str | None = None


class ThesisProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approach: str = Field("", max_length=200)
    language: str = Field("", max_length=80)
    institution: str = Field("", max_length=300)
    department: str = Field("", max_length=300)
    degree: str = Field("", max_length=200)
    supervisors: str = Field("", max_length=500)
    submission_date: str = Field("", max_length=80)


def validate_project_layout(paper_type: str, template: str, target: int, profile: ThesisProfile | None) -> None:
    if (paper_type == "thesis") != (template == "thesis"):
        raise ValueError("The thesis layout is only for full theses and is required for them")
    if paper_type != "thesis":
        if target > 30_000:
            raise ValueError("Papers and individual chapters have a 30,000-word target limit")
        if profile is not None:
            raise ValueError("Thesis details require a full thesis project")


class ProjectCreate(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    domain: str = Field(min_length=2, max_length=200)
    topic: str = Field(min_length=10, max_length=5000)
    venue: str | None = Field(None, max_length=300)
    paper_type: PaperType = "conference"
    thesis_profile: ThesisProfile | None = None
    target_word_count: int = Field(6000, ge=500, le=100_000)
    citation_style: CitationStyle = "ieee"
    template: TemplateKey = "general"
    objectives: list[str] = []
    research_questions: list[str] = []
    keywords: list[str] = []
    authors: list[AuthorIn] = []
    voice_profile: VoiceProfile | None = None
    allow_paid_models: bool = False

    @model_validator(mode="after")
    def check_layout(self):
        if self.paper_type == "thesis" and "template" not in self.model_fields_set:
            self.template = "thesis"
        validate_project_layout(self.paper_type, self.template, self.target_word_count, self.thesis_profile)
        return self


class ProjectUpdate(BaseModel):
    question_adoptions: dict[str, Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=dict, max_length=30)
    plan_base: datetime | None = None
    title: str | None = Field(None, min_length=3, max_length=500)
    domain: str | None = None
    topic: str | None = None
    venue: str | None = None
    paper_type: PaperType | None = None
    thesis_profile: ThesisProfile | None = None
    target_word_count: int | None = Field(None, ge=500, le=100_000)
    citation_style: CitationStyle | None = None
    template: TemplateKey | None = None
    objectives: list[str] | None = None
    research_questions: list[str] | None = None
    problem_statement: str | None = None
    keywords: list[str] | None = None
    voice_profile: dict[str, Any] | None = None
    status: Literal["draft", "in_review", "submitted", "archived"] | None = None
    allow_paid_models: bool | None = None


class SectionBrief(ORM):
    id: uuid.UUID
    key: str
    title: str
    position: int
    status: str
    origin: str
    word_target: int | None


class ProjectOut(ORM):
    id: uuid.UUID
    owner_id: uuid.UUID
    title: str
    domain: str
    topic: str
    venue: str | None
    paper_type: str
    thesis_profile: ThesisProfile | None = None
    target_word_count: int
    citation_style: str
    template: str
    objectives: list[str]
    research_questions: list[str]
    problem_statement: str | None
    keywords: list[str]
    voice_profile: dict[str, Any]
    research_gaps: list[dict[str, Any]]
    status: str
    allow_paid_models: bool
    created_at: datetime
    updated_at: datetime


class ProjectSummary(ORM):
    id: uuid.UUID
    title: str
    domain: str
    venue: str | None
    status: str
    template: str
    updated_at: datetime
    word_count: int = 0
    sections_drafted: int = 0
    sections_total: int = 0
    sources: int = 0
    role: str = "owner"


# ---------------------------------------------------------------- sections
class SectionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    parent_id: uuid.UUID | None = None
    key: str | None = Field(None, max_length=60)
    position: int | None = None
    guidance: str | None = None
    word_target: int | None = None


class SectionUpdate(BaseModel):
    title: str | None = Field(None, max_length=300)
    guidance: str | None = None
    author_notes: str | None = None
    word_target: int | None = None
    status: Literal["empty", "drafted", "approved"] | None = None
    content_html: str | None = Field(None, max_length=2_000_000)
    base_version: int | None = None  # optimistic concurrency
    change_source: Literal["author", "ai_generate", "ai_edit", "autosave"] = "author"
    ai_log_id: uuid.UUID | None = None
    summary: str | None = None


class SectionOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    parent_id: uuid.UUID | None
    key: str
    title: str
    position: int
    guidance: str | None
    author_notes: str | None
    content_html: str
    content_text: str
    word_target: int | None
    status: str
    origin: str
    version: int
    updated_at: datetime


class OutlineItem(SectionOut):
    number: str | None
    role: str


class ReorderIn(BaseModel):
    section_ids: list[uuid.UUID]
    parents: dict[uuid.UUID, uuid.UUID | None] = Field(default_factory=dict)


class VersionOut(ORM):
    id: uuid.UUID
    version: int
    change_source: str
    action: str | None
    summary: str | None
    created_by: uuid.UUID | None
    ai_log_id: uuid.UUID | None
    created_at: datetime
    content_html: str | None = None


# ---------------------------------------------------------------- AI
class AIWriteIn(BaseModel):
    action: Literal["generate", "regenerate", "expand", "summarize", "improve_clarity", "refine",
                    "brainstorm", "thesis_statement", "takeaways", "structure_notes", "paragraph",
                    "literature_review", "introduction", "conclusion", "survey_questions"]
    instructions: str | None = Field(None, max_length=2000)
    selection: str | None = Field(None, max_length=30000)
    survey_relevant: bool = False

    @model_validator(mode="after")
    def check_survey(self):
        if self.action == "survey_questions" and not self.survey_relevant:
            raise ValueError("Confirm that this study uses a survey before requesting questions")
        return self


class RefineIn(BaseModel):
    text: str = Field(min_length=20, max_length=20000)
    project_id: uuid.UUID | None = None
    goals: list[Literal["clarity", "concision", "flow", "sentence_variety", "voice", "terminology"]] = [
        "clarity", "flow", "sentence_variety"]
    instructions: str | None = Field(None, max_length=1000)


class AIDecisionIn(BaseModel):
    decision: Literal["accepted", "rejected", "modified"]


class AnalyzeIn(BaseModel):
    text: str = Field(min_length=1, max_length=100000)
    project_id: uuid.UUID | None = None


# ---------------------------------------------------------------- runs
class OutlineApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_fields: list[Literal["problem_statement", "objectives", "research_questions", "keywords"]] = []
    guidance_keys: list[str] = []
    additions: dict[str, str] = {}

    @model_validator(mode="after")
    def validate_selection(self):
        if not (self.plan_fields or self.guidance_keys or self.additions):
            raise ValueError("Select at least one proposed change")
        if any(not title.strip() or len(title) > 300 or "\x00" in title for title in self.additions.values()):
            raise ValueError("Each new section needs a title of up to 300 characters")
        return self


class RunCreate(BaseModel):
    workflow: Literal["discovery", "outline", "review", "verify_references"]
    params: dict[str, Any] = {}
    idempotency_key: str | None = Field(None, max_length=100)
    priority: Literal["high", "normal", "low"] = "normal"


class RunOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    workflow: str
    status: str
    params: dict[str, Any]
    result: dict[str, Any]
    progress: list[dict[str, Any]]
    error: str | None
    attempts: int
    created_at: datetime
    finished_at: datetime | None


# ---------------------------------------------------------------- sources & documents
class SearchScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    library_only: bool = False
    year_from: int | None = Field(None, ge=1000, le=9999, strict=True)
    year_to: int | None = Field(None, ge=1000, le=9999, strict=True)
    providers: list[Literal["openalex", "crossref", "semantic_scholar", "arxiv", "pubmed"]] | None = None

    @model_validator(mode="after")
    def check_scope(self):
        if self.year_from and self.year_to and self.year_from > self.year_to:
            raise ValueError("Start year must not exceed end year")
        if self.library_only and self.providers:
            raise ValueError("Library-only searches cannot use external providers")
        if not self.library_only and self.providers == []:
            raise ValueError("Choose a provider or search the project library only")
        if self.providers and len(set(self.providers)) != len(self.providers):
            raise ValueError("Choose each provider only once")
        return self


class DiscoveryInputs(SearchScope):
    queries: list[Annotated[str, Field(min_length=3, max_length=300)]] = Field(default_factory=list, max_length=8)
    per_provider: int = Field(6, ge=1, le=25, strict=True)
    max_analyze: int = Field(12, ge=1, le=40, strict=True)


class SearchIn(SearchScope):
    query: str = Field(min_length=3, max_length=300)
    limit: int = Field(8, ge=1, le=25)


class SourceAdd(BaseModel):
    provider: str
    title: str
    authors: list[str] = []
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


class SourceUpdate(BaseModel):
    included: bool | None = None
    themes: list[str] | None = None


class SourceOut(ORM):
    id: uuid.UUID
    provider: str
    doi: str | None
    title: str
    authors: list[str]
    year: int | None
    venue: str | None
    abstract: str | None
    url: str | None
    pdf_url: str | None
    citation_count: int | None
    relevance_score: float | None
    included: bool
    themes: list[str]
    analysis: dict[str, Any]
    created_at: datetime


DocumentPurpose = Literal["evidence", "notes", "guidelines", "draft", "style"]


class RuleValue(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=200)


class RuleCandidate(RuleValue):
    page: int = Field(ge=1)
    passage: str = Field(min_length=1, max_length=380)


class ConfirmedRule(RuleCandidate):
    document_id: uuid.UUID


class OutlineInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    confirmed_rules: list[ConfirmedRule] = Field(default_factory=list, max_length=20)
    manual_rules: list[RuleValue] = Field(default_factory=list, max_length=20)


class OutlineData(BaseModel):
    candidates: list[RuleCandidate] = []
    warnings: list[str] = []


class DocumentOut(ORM):
    purpose: DocumentPurpose
    imported_at: datetime | None
    outline_data: OutlineData | None
    id: uuid.UUID
    source_id: uuid.UUID | None
    filename: str
    content_type: str
    size_bytes: int
    status: str
    page_count: int | None
    error: str | None
    is_style_reference: bool
    style_consent: bool
    created_at: datetime


class DraftSection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=300, pattern=r"^[^\x00]+$")
    level: int = Field(ge=1, le=9)
    text: str = Field(max_length=2_000_000, pattern=r"^[^\x00]*$")


class DraftImport(BaseModel):
    sections: list[DraftSection] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_import(self):
        if sum(len(s.text) for s in self.sections) > 2_000_000:
            raise ValueError("Import up to 2,000,000 characters at a time")
        previous = 0
        for section in self.sections:
            if section.level > previous + 1:
                raise ValueError("Start at level 1 and do not skip heading levels")
            previous = section.level
        return self


class DraftPreview(DraftImport):
    warnings: list[str]
    citations: list[str]
    figures: list[str]


class GapUpdate(BaseModel):
    gap_id: uuid.UUID | None = None
    author_validated: bool | None = None
    status: Literal["hypothesis", "accepted", "rejected"] | None = None
    notes: str | None = None


# ---------------------------------------------------------------- references & evidence
class ReferenceIn(BaseModel):
    title: str = Field(min_length=3)
    authors: list[str] = []
    year: int | None = Field(None, ge=1500, le=2100)
    venue: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    publisher: str | None = None
    doi: str | None = None
    url: str | None = None
    entry_type: Literal["article", "inproceedings", "book", "misc"] = "article"


class ReferenceUpdate(BaseModel):
    title: str | None = None
    authors: list[str] | None = None
    year: int | None = None
    venue: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    publisher: str | None = None
    doi: str | None = None
    url: str | None = None
    entry_type: str | None = None


class DoiIn(BaseModel):
    doi: str = Field(min_length=6, max_length=255)


class ReferenceOut(ORM):
    id: uuid.UUID
    source_id: uuid.UUID | None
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
    verification_status: str
    verification_details: dict[str, Any]
    verified_at: datetime | None
    formatted: str | None = None
    cited_count: int = 0


class EvidenceOut(ORM):
    id: uuid.UUID
    section_id: uuid.UUID | None
    claim_text: str
    reference_id: uuid.UUID | None
    source_id: uuid.UUID | None
    source_passage: str | None
    locator: str | None
    status: str
    notes: str | None
    updated_at: datetime


class EvidenceUpdate(BaseModel):
    status: Literal["supported", "partially_supported", "unsupported", "contradicted", "needs_review",
                    "author_verified"] | None = None
    notes: str | None = None
    source_passage: str | None = None


# ---------------------------------------------------------------- reviews/comments/exports
class ReviewOut(ORM):
    id: uuid.UUID
    section_id: uuid.UUID | None
    kind: str
    scores: dict[str, Any]
    metrics: dict[str, Any]
    issues: list[dict[str, Any]]
    summary: str | None
    created_at: datetime


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    section_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    quote: str | None = Field(None, max_length=2000)


class CommentOut(ORM):
    id: uuid.UUID
    section_id: uuid.UUID | None
    author_id: uuid.UUID | None
    author_name: str | None = None
    parent_id: uuid.UUID | None
    body: str
    quote: str | None
    resolved: bool
    created_at: datetime


class CommentUpdate(BaseModel):
    body: str | None = None
    resolved: bool | None = None


class ExportCreate(BaseModel):
    format: Literal["docx", "pdf", "latex", "bibtex", "markdown"]
    template: TemplateKey | None = None
    idempotency_key: str | None = Field(None, max_length=100)


class ExportOut(ORM):
    id: uuid.UUID
    format: str
    template: str
    package_revision: str | None
    status: str
    filename: str | None
    error: str | None
    warnings: list[str]
    created_at: datetime


class AILogOut(ORM):
    id: uuid.UUID
    section_id: uuid.UUID | None
    agent: str
    task: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: int
    status: str
    contribution_type: str
    author_decision: str | None
    created_at: datetime


# ---------------------------------------------------------------- pricing
class PricingPlanUpsert(BaseModel):
    plan_key: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(None, max_length=300)
    currency: Literal["USD"] = "USD"
    monthly_price_usd: float = Field(ge=0, le=99999)
    yearly_price_usd: float | None = Field(None, ge=0, le=99999)
    monthly_word_limit: int = Field(ge=0, le=50_000_000)
    per_input_word_limit: int = Field(ge=0, le=200_000)
    features: list[str] = []
    is_active: bool = True
    sort_order: int = Field(0, ge=0, le=1000)


class PricingPlanOut(ORM):
    id: uuid.UUID
    plan_key: str
    name: str
    description: str | None
    currency: str
    monthly_price_usd: float
    yearly_price_usd: float | None
    monthly_word_limit: int
    per_input_word_limit: int
    features: list[str]
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class RazorpayOrderIn(BaseModel):
    plan_key: str = Field(min_length=2, max_length=30)
    billing_cycle: Literal["monthly", "yearly"] = "monthly"


class RazorpayOrderOut(BaseModel):
    order_id: str
    amount_minor: int
    currency: str
    key_id: str
    plan_key: str
    billing_cycle: str
    amount_usd: float
    fx_rate_usd_to_inr: float


class RazorpayVerifyIn(BaseModel):
    razorpay_order_id: str = Field(min_length=6, max_length=100)
    razorpay_payment_id: str = Field(min_length=6, max_length=100)
    razorpay_signature: str = Field(min_length=16, max_length=255)
