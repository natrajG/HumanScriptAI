import { api } from "./client";

export interface RewriteChunk {
  original: string;
  rewritten: string | null;
  status: "pending" | "done";
  note: string | null;
}

export type QualityScores = Record<"clarity" | "flow" | "meaning_preserved" | "citation_integrity", number> &
  Partial<Record<"naturalness" | "voice_match" | "academic_tone", number>>;

export interface QualityReviewer {
  provider: string;
  same_provider_fallback?: boolean;
  model?: string;
  score?: number;
  verdict?: "pass" | "needs_improvement";
  issues?: string[];
  suggestions?: string[];
  error?: string;
}

export interface SectionQuality {
  status: "ok" | "unavailable" | "disabled" | "stale" | "retained";
  reason?: string;
  retry_at?: number;
  completed_windows?: unknown[];
  total_windows?: number;
  score?: number;
  scores?: QualityScores;
  passed?: boolean;
  style_issue?: string;
  pass_votes?: number;
  threshold?: number;
  reviewers?: QualityReviewer[];
}

export interface RewriteSection {
  index: number;
  heading: string;
  verbatim: boolean;
  original: string;
  rewritten: string | null;
  status: "pending" | "running" | "done" | "kept";
  chunks: RewriteChunk[];
  edited?: boolean;
  auto_revised?: boolean;
  kept_original?: boolean;
  quality?: SectionQuality;
  preservation_issues?: string[];
  assessment?: {
    overall_status?: "passed" | "failed" | "review_required" | "unavailable";
    integrity?: Record<string, { status: "passed" | "failed"; issues: string[] }>;
    status?: "assessed" | "retained" | "unavailable";
    structures?: { chunk: number; reasons: string[]; proposal: string }[];
    dimensions: Record<string, { status: "passed" | "needs_review" | "unavailable"; issues: string[]; score: number | null }>;
    independent_review: boolean;
    evidence_issues: string[];
    recommendations: string[];
  };
}

export type WritingStyle = "normal" | "structured" | "academic";
export const profiles = {
  auto: "Automatic", research: "Academic research paper", ieee: "IEEE conference paper",
  journal: "Journal article", scientific: "Scientific research", engineering: "Engineering and technical documentation",
  cs: "Computer science research", literature: "Literature review", thesis: "Thesis and dissertation",
  professional: "General professional writing", business: "Business reports",
  proposal: "Research proposal", conference: "Conference paper", technical: "Technical report",
};
export type Profile = keyof typeof profiles;
export type Language = "auto" | "en" | "en-US" | "en-GB";
export type Intensity = "light" | "standard" | "full";
export const stages = {
  analysis: "Analyzing content", evidence: "Checking research terminology", structure: "Improving structure",
  language: "Editing language", validation: "Validating meaning", output: "Preparing final output",
  queued: "Queued", done: "Rewriting complete",
};

export interface RewriteJob {
  unpriced_models?: string[];
  fallback_writers?: string[];
  coverage?: { assessed: number; retained: number; unavailable: number };
  changes?: { unchanged: number[]; limited: number[]; mostly_unchanged: boolean } | null;
  id: string;
  filename: string;
  mode: Intensity;
  stage?: keyof typeof stages;
  analysis?: { profile: Profile; inferred: boolean };
  language?: Language;
  style?: WritingStyle;
  title: string;
  author_lines: string[];
  keywords: string;
  status: "queued" | "running" | "validating" | "done" | "error";
  error: string | null;
  models: string[];
  sections: RewriteSection[];
  progress: { done: number; total: number };
  word_count: number;
  validation_progress?: { done: number; total: number };
  quality?: {
    score: number;
    sections_checked: number;
    sections_passed: number;
    models: string[];
    threshold: number;
  } | null;
}

export type RewriteFormat = "docx" | "pdf" | "txt";

export const rewriteApi = {
  create: (input: File | string, mode: Intensity, style: WritingStyle = "normal",
           profile: Profile = "auto", language: Language = "auto") => {
    const fd = new FormData();
    if (typeof input === "string") fd.append("text", input);
    else fd.append("file", input);
    fd.append("language", language);
    fd.append("profile", profile);
    fd.append("mode", mode);
    fd.append("style", style);
    return api.post<RewriteJob>("/rewrite/jobs", fd);
  },
  get: (id: string) => api.get<RewriteJob>(`/rewrite/jobs/${id}`),
  editSection: (id: string, index: number, rewritten: string) =>
    api.patch<RewriteJob>(`/rewrite/jobs/${id}/sections/${index}`, { rewritten }),
  validateSection: (id: string, index: number) =>
    api.post<RewriteJob>(`/rewrite/jobs/${id}/sections/${index}/validate`),
  download: (id: string, format: RewriteFormat, version: "rewritten" | "original" = "rewritten") =>
    api.blob(`/rewrite/jobs/${id}/download`, { query: { format, version } }),
};
