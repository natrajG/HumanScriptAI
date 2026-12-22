/**
 * TypeScript mirror of backend/app/schemas/api.py (Pydantic v2) plus the untyped dict responses
 * returned by the API routers. UUIDs and datetimes are serialised as strings.
 */

export type UUID = string;
export type ISODate = string;
export type JsonObject = Record<string, unknown>;

export type CitationStyle = "ieee" | "apa" | "acm" | "springer" | "elsevier";
export type TemplateKey = "ieee" | "acm" | "springer" | "elsevier" | "apa";
export type ProjectRole = "owner" | "editor" | "reviewer" | "viewer";
export type PaperType = "conference" | "journal" | "workshop" | "review" | "thesis_chapter";
export type ProjectStatus = "draft" | "in_review" | "submitted" | "archived";

// ------------------------------------------------------------------ auth
export interface RegisterIn { email: string; full_name: string; password: string }
export interface LoginIn { email: string; password: string }
export interface RefreshIn { refresh_token: string }
export interface TokenOut { access_token: string; refresh_token: string; token_type: string; expires_in: number }

export interface UserOut {
  id: UUID;
  email: string;
  full_name: string;
  role: string;
  affiliation: string | null;
  orcid: string | null;
  training_consent: boolean;
  preferences: JsonObject;
  created_at: ISODate;
}

export interface UserUpdate {
  full_name?: string | null;
  affiliation?: string | null;
  orcid?: string | null;
  training_consent?: boolean | null;
  preferences?: JsonObject | null;
}

// ------------------------------------------------------------------ projects
export interface AuthorIn {
  name: string;
  email?: string | null;
  affiliation?: string | null;
  orcid?: string | null;
  role?: ProjectRole;
  is_corresponding?: boolean;
}

export interface AuthorUpdate {
  name?: string | null;
  affiliation?: string | null;
  orcid?: string | null;
  role?: ProjectRole | null;
  position?: number | null;
  is_corresponding?: boolean | null;
}

export interface AuthorOut {
  id: UUID;
  user_id: UUID | null;
  name: string;
  email: string | null;
  affiliation: string | null;
  orcid: string | null;
  role: ProjectRole | string;
  position: number;
  is_corresponding: boolean;
}

export type Formality = "formal" | "semi-formal";
export type TechnicalDepth = "introductory" | "intermediate" | "expert";
export type SentenceComplexity = "simple" | "moderate" | "complex";
export type ParagraphLength = "short" | "medium" | "long";
export type Person = "first_plural" | "third" | "first_singular";

export interface VoiceProfile {
  formality?: Formality | null;
  technical_depth?: TechnicalDepth | null;
  sentence_complexity?: SentenceComplexity | null;
  paragraph_length?: ParagraphLength | null;
  person?: Person | null;
  writing_style?: string | null;
  preferred_terms?: string[];
  avoid_terms?: string[];
  style_notes?: string | null;
  /** Server-derived from consented style references (read-only). */
  learned?: JsonObject;
  learned_from?: string[];
}

export interface ProjectCreate {
  title: string;
  domain: string;
  topic: string;
  venue?: string | null;
  paper_type?: PaperType;
  target_word_count?: number;
  citation_style?: CitationStyle;
  template?: TemplateKey;
  objectives?: string[];
  research_questions?: string[];
  keywords?: string[];
  authors?: AuthorIn[];
  voice_profile?: VoiceProfile | null;
  allow_paid_models?: boolean;
}

export interface ProjectUpdate {
  title?: string | null;
  domain?: string | null;
  topic?: string | null;
  venue?: string | null;
  paper_type?: string | null;
  target_word_count?: number | null;
  citation_style?: CitationStyle | null;
  template?: TemplateKey | null;
  objectives?: string[] | null;
  research_questions?: string[] | null;
  problem_statement?: string | null;
  keywords?: string[] | null;
  voice_profile?: VoiceProfile | null;
  status?: ProjectStatus | null;
  allow_paid_models?: boolean | null;
}

export type GapStatus = "hypothesis" | "accepted" | "rejected";

export interface ResearchGap {
  hypothesis?: string;
  rationale?: string;
  potential_contribution?: string;
  supporting_sources?: UUID[];
  confidence?: "low" | "medium" | "high" | string;
  status?: GapStatus;
  author_validated?: boolean;
  notes?: string | null;
  [key: string]: unknown;
}

export interface GapUpdate { author_validated?: boolean | null; status?: GapStatus | null; notes?: string | null }

export interface ProjectOut {
  id: UUID;
  owner_id: UUID;
  title: string;
  domain: string;
  topic: string;
  venue: string | null;
  paper_type: PaperType | string;
  target_word_count: number;
  citation_style: CitationStyle | string;
  template: TemplateKey | string;
  objectives: string[];
  research_questions: string[];
  problem_statement: string | null;
  keywords: string[];
  voice_profile: VoiceProfile;
  research_gaps: ResearchGap[];
  status: ProjectStatus | string;
  allow_paid_models: boolean;
  created_at: ISODate;
  updated_at: ISODate;
}

export interface ProjectSummary {
  id: UUID;
  title: string;
  domain: string;
  venue: string | null;
  status: string;
  template: string;
  updated_at: ISODate;
  word_count: number;
  sections_drafted: number;
  sections_total: number;
  sources: number;
  role: ProjectRole | string;
}

// ------------------------------------------------------------------ sections
export type SectionStatus = "empty" | "drafting" | "drafted" | "approved";
export type ChangeSource = "author" | "ai_generate" | "ai_edit" | "autosave";

export interface SectionBrief {
  id: UUID;
  key: string;
  title: string;
  position: number;
  status: string;
  origin: string;
  word_target: number | null;
}

export interface SectionCreate {
  title: string;
  key?: string | null;
  position?: number | null;
  guidance?: string | null;
  word_target?: number | null;
}

export interface SectionUpdate {
  title?: string | null;
  guidance?: string | null;
  author_notes?: string | null;
  word_target?: number | null;
  status?: "empty" | "drafted" | "approved" | null;
  content_html?: string | null;
  base_version?: number | null;
  change_source?: ChangeSource;
  ai_log_id?: UUID | null;
  summary?: string | null;
}

export interface SectionOut {
  id: UUID;
  project_id: UUID;
  key: string;
  title: string;
  position: number;
  guidance: string | null;
  author_notes: string | null;
  content_html: string;
  content_text: string;
  word_target: number | null;
  status: SectionStatus | string;
  origin: string;
  version: number;
  updated_at: ISODate;
}

export interface ReorderIn { section_ids: UUID[] }

export interface VersionOut {
  id: UUID;
  version: number;
  change_source: string;
  action: string | null;
  summary: string | null;
  created_by: UUID | null;
  ai_log_id: UUID | null;
  created_at: ISODate;
  content_html: string | null;
}

// ------------------------------------------------------------------ AI
export type AIAction = "generate" | "regenerate" | "expand" | "summarize" | "improve_clarity" | "refine";

export interface AIWriteIn { action: AIAction; instructions?: string | null; selection?: string | null }

export type RefineGoal = "clarity" | "concision" | "flow" | "sentence_variety" | "voice" | "terminology";

export interface RefineIn { text: string; project_id?: UUID | null; goals: RefineGoal[]; instructions?: string | null }

export interface AIDecisionIn { decision: "accepted" | "rejected" | "modified" }

export interface AnalyzeIn { text: string; project_id?: UUID | null }

export type IssueSeverity = "info" | "minor" | "major" | string;

export interface QualityIssue {
  category: string;
  severity: IssueSeverity;
  message: string;
  excerpt?: string | null;
  suggestion?: string | null;
  section?: string;
  [key: string]: unknown;
}

/** /quality/analyze response and proposal.quality */
export interface QualityReport {
  metrics: Record<string, number | null>;
  scores: Record<string, number | null>;
  criteria: Record<string, string>;
  issues: QualityIssue[];
}

export interface StreamSource { label: string; title: string; year?: number | null; doi?: string | null; url?: string | null; source_id?: UUID }

export interface AIProposal {
  html: string;
  text: string;
  word_count: number;
  cited_keys: string[];
  invalid_citation_labels: string[];
  placeholders: string[];
  quality: QualityReport;
  ai_log_id: UUID | null;
  sources: { label: string; source_id: UUID; title: string }[];
  action: AIAction;
  base_version: number;
}

export interface DiffOp { op: "equal" | "insert" | "delete"; text: string }

export interface ScoreSnapshot { scores: Record<string, number | null>; metrics: Record<string, number | null> }

export interface RefineOut {
  retained?: boolean;
  assessment?: {
    status: "retained" | "local_only";
    structure: { changed: boolean; proposal: string | null; reasons: string[] };
    integrity?: Record<string, { status: "passed" | "failed"; issues: string[] }>;
  };
  revised: string;
  diff: DiffOp[];
  ai_log_id: UUID;
  before: ScoreSnapshot;
  after: ScoreSnapshot;
  warnings: string[];
  model: string;
}

export interface TechnicalReviewIssue {
  severity?: IssueSeverity;
  category?: string;
  excerpt?: string;
  problem?: string;
  suggestion?: string;
}

export interface TechnicalReviewOut { issues?: TechnicalReviewIssue[]; missing_details?: string[]; summary?: string }

export interface CitationSuggestion {
  sentence: string;
  reason?: string | null;
  support?: string | null;
  cite_key?: string;
  reference_id?: UUID;
  source_title?: string;
  doi?: string | null;
  url?: string | null;
}

export interface CitationSuggestionsOut { suggestions: CitationSuggestion[]; note?: string }

export interface AILogOut {
  id: UUID;
  section_id: UUID | null;
  agent: string;
  task: string;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  latency_ms: number;
  status: string;
  contribution_type: string;
  author_decision: string | null;
  created_at: ISODate;
}

// ------------------------------------------------------------------ runs
export type Workflow = "discovery" | "outline" | "review" | "verify_references";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";

export interface RunCreate {
  workflow: Workflow;
  params?: JsonObject;
  idempotency_key?: string | null;
  priority?: "high" | "normal" | "low";
}

export interface RunProgressEntry { step: string; detail?: string; at?: ISODate }

export interface RunOut {
  id: UUID;
  project_id: UUID;
  workflow: Workflow | string;
  status: RunStatus | string;
  params: JsonObject;
  result: JsonObject;
  progress: RunProgressEntry[];
  error: string | null;
  attempts: number;
  created_at: ISODate;
  finished_at: ISODate | null;
}

// ------------------------------------------------------------------ sources & documents
export type SearchProvider = "openalex" | "crossref" | "semantic_scholar" | "arxiv" | "pubmed";

export interface SearchIn { query: string; providers?: SearchProvider[] | null; limit?: number }

export interface PaperRecord {
  provider: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  doi: string | null;
  abstract: string | null;
  url: string | null;
  pdf_url: string | null;
  external_id: string | null;
  citation_count: number | null;
  volume: string | null;
  issue: string | null;
  pages: string | null;
  publisher: string | null;
  entry_type: string;
  in_library: boolean;
}

export interface SearchOut { records: PaperRecord[]; errors: Record<string, string> | string[] | JsonObject }

export type SourceAdd = Omit<PaperRecord, "in_library" | "entry_type"> & { entry_type?: string };

export interface SourceUpdate { included?: boolean | null; themes?: string[] | null }

export interface SourceOut {
  id: UUID;
  provider: string;
  doi: string | null;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  abstract: string | null;
  url: string | null;
  pdf_url: string | null;
  citation_count: number | null;
  relevance_score: number | null;
  included: boolean;
  themes: string[];
  analysis: JsonObject;
  created_at: ISODate;
}

export interface Passage { index: number; page: number | null; text: string }

export interface DocumentOut {
  id: UUID;
  source_id: UUID | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: "pending" | "processing" | "ready" | "failed" | string;
  page_count: number | null;
  error: string | null;
  is_style_reference: boolean;
  style_consent: boolean;
  created_at: ISODate;
}

export interface LiteratureRow {
  source_id: UUID;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  doi: string | null;
  url: string | null;
  themes: string[];
  problem: string | null;
  methodology: string | null;
  dataset: string | null;
  findings: string | null;
  limitations: string | null;
  relevance: string | null;
  analysis_basis: string | null;
}

export interface MatrixTheme { name?: string; summary?: string; sources?: UUID[] }
export interface MatrixApproach { approach?: string; sources?: UUID[] }
export interface MatrixLimitation { limitation?: string; sources?: UUID[] }

export interface LiteratureMatrix {
  themes?: MatrixTheme[];
  common_approaches?: MatrixApproach[];
  limitations?: MatrixLimitation[];
  rows?: JsonObject[];
}

export interface LiteratureOut { matrix: LiteratureMatrix; rows: LiteratureRow[]; gaps: ResearchGap[] }

// ------------------------------------------------------------------ references & evidence
export type EntryType = "article" | "inproceedings" | "book" | "misc";
export type VerificationStatus = "verified" | "mismatch" | "suspicious" | "not_found" | "unverified" | "error";

export interface ReferenceIn {
  title: string;
  authors?: string[];
  year?: number | null;
  venue?: string | null;
  volume?: string | null;
  issue?: string | null;
  pages?: string | null;
  publisher?: string | null;
  doi?: string | null;
  url?: string | null;
  entry_type?: EntryType;
}

export type ReferenceUpdate = Partial<Omit<ReferenceIn, "entry_type">> & { entry_type?: string | null };

export interface DoiIn { doi: string }

export interface ReferenceOut {
  id: UUID;
  source_id: UUID | null;
  cite_key: string;
  entry_type: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  volume: string | null;
  issue: string | null;
  pages: string | null;
  publisher: string | null;
  doi: string | null;
  url: string | null;
  verification_status: VerificationStatus | string;
  verification_details: JsonObject & { problems?: string[]; method?: string; error?: string };
  verified_at: ISODate | null;
  formatted: string | null;
  cited_count: number;
}

export type EvidenceStatus =
  | "supported" | "partially_supported" | "unsupported" | "contradicted" | "needs_review" | "author_verified";

export interface EvidenceOut {
  id: UUID;
  section_id: UUID | null;
  claim_text: string;
  reference_id: UUID | null;
  source_id: UUID | null;
  source_passage: string | null;
  locator: string | null;
  status: EvidenceStatus | string;
  notes: string | null;
  updated_at: ISODate;
}

export interface EvidenceUpdate { status?: EvidenceStatus | null; notes?: string | null; source_passage?: string | null }

export interface DedupeOut { merged: { removed: string; kept: string }[] }

// ------------------------------------------------------------------ reviews / comments / exports
export interface ReviewOut {
  id: UUID;
  section_id: UUID | null;
  kind: string;
  scores: Record<string, number | null>;
  metrics: JsonObject;
  issues: QualityIssue[];
  summary: string | null;
  created_at: ISODate;
}

export interface CommentIn { body: string; section_id?: UUID | null; parent_id?: UUID | null; quote?: string | null }

export interface CommentOut {
  id: UUID;
  section_id: UUID | null;
  author_id: UUID | null;
  author_name: string | null;
  parent_id: UUID | null;
  body: string;
  quote: string | null;
  resolved: boolean;
  created_at: ISODate;
}

export interface CommentUpdate { body?: string | null; resolved?: boolean | null }

export type ExportFormat = "docx" | "pdf" | "latex" | "bibtex" | "markdown";

export interface ExportCreate { format: ExportFormat; template?: TemplateKey | null; idempotency_key?: string | null }

export interface ExportOut {
  id: UUID;
  format: ExportFormat | string;
  template: string;
  status: "queued" | "processing" | "ready" | "failed" | string;
  filename: string | null;
  error: string | null;
  warnings: string[];
  created_at: ISODate;
}

export interface TemplateInfo {
  key: TemplateKey;
  name: string;
  citation_style: string;
  columns: number;
  abstract_max_words: number | null;
  keywords: [number | null, number | null];
  required_sections: string[];
  ai_disclosure: string;
  notes: string | null;
}

export interface PreviewOut { content: string; warnings: string[] }

export interface TransparencySection {
  section_id: UUID;
  title: string;
  origin: string;
  version: number;
  ai_suggestions: number;
  accepted: number;
  modified: number;
  rejected: number;
  status: string;
}

export interface TransparencyOut {
  sections: TransparencySection[];
  agents: Record<string, { calls: number; tokens: number; cost_usd: number; errors: number }>;
  models: string[];
  references: Record<string, number>;
  evidence_claims: Record<string, number>;
  local_share: number | null;
  venue_policy: { template: string; requirement: string };
  suggested_disclosure: string;
}

export interface UsageByModel {
  provider: string;
  model: string;
  calls: number;
  tokens: number;
  cost_usd: number;
  avg_latency_ms: number;
}

export interface UsageOut {
  plan: string | null;
  status: string | null;
  period_start: ISODate;
  monthly_paid_token_quota: number;
  paid_tokens_used: number;
  local_tokens_used: number;
  cost_usd_period: number;
  trial_ends_at?: ISODate | null;
  trial_used?: boolean;
  payment_gateway_enabled?: boolean;
  by_model: UsageByModel[];
}

export interface DashboardRun { id: UUID; project_id: UUID; workflow: string; status: string; created_at: ISODate }

export interface DashboardOut {
  projects: ProjectSummary[];
  total_projects: number;
  total_words: number;
  recent_runs: DashboardRun[];
  attention: { unsupported_claims: number; unverified_references: number };
  usage: UsageOut;
}

export interface LLMProviderStatus {
  provider: string;
  configured: boolean;
  healthy: boolean;
  local: boolean;
  models: Record<string, string>;
}

export interface LLMProvidersOut { policy: string; paid_fallback: boolean; providers: LLMProviderStatus[] }

export interface AuthProvidersOut {
  google: { enabled: boolean };
}

export interface PricingPlanOut {
  id: UUID;
  plan_key: string;
  name: string;
  description: string | null;
  currency: "USD" | string;
  monthly_price_usd: number;
  yearly_price_usd: number | null;
  monthly_word_limit: number;
  per_input_word_limit: number;
  features: string[];
  is_active: boolean;
  sort_order: number;
  created_at: ISODate;
  updated_at: ISODate;
}

export interface PricingPlanUpsert {
  plan_key: string;
  name: string;
  description?: string | null;
  currency?: "USD";
  monthly_price_usd: number;
  yearly_price_usd?: number | null;
  monthly_word_limit: number;
  per_input_word_limit: number;
  features: string[];
  is_active: boolean;
  sort_order: number;
}

export interface RazorpayOrderIn {
  plan_key: string;
  billing_cycle: "monthly" | "yearly";
}

export interface RazorpayOrderOut {
  order_id: string;
  amount_minor: number;
  currency: string;
  key_id: string;
  plan_key: string;
  billing_cycle: string;
  amount_usd: number;
  fx_rate_usd_to_inr: number;
}

export interface RazorpayVerifyIn {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

export interface BillingSummaryOut {
  subscription: {
    plan: string;
    status: string;
    trial_ends_at: ISODate | null;
    trial_used: boolean;
    monthly_token_quota: number;
  };
  payment_gateway: { provider: string; enabled: boolean };
  recent_payments: Array<{
    id: UUID;
    plan_key: string;
    billing_cycle: string;
    amount_usd: number;
    charge_currency: string;
    amount_charged: number;
    fx_rate_usd_to_inr: number;
    status: string;
    created_at: ISODate;
  }>;
}
