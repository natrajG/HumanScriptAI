import { api } from "./client";

export type AssessmentEngine = "indicators" | "quality" | "similarity";
export interface ComparisonInput {
  document_ids: string[];
  permission_confirmed: boolean;
  include_quotations: boolean;
  include_references: boolean;
}
export interface AssessmentSegment {
  id: string;
  start: number;
  end: number;
  page: number;
  section: string;
  kind: string;
  word_count: number;
  sentences: { start: number; end: number }[];
}
export interface SnapshotSource {
  kind: string;
  section_id?: string;
  version?: number;
  document_id?: string;
  rewrite_id?: string;
  filename?: string;
  sections?: { section_id: string; version: number; page: number }[];
}
export interface SnapshotSummary {
  id: string;
  project_id: string | null;
  title: string;
  content_hash: string;
  source: SnapshotSource;
  created_at: string;
}
export interface AssessmentSnapshot extends SnapshotSummary {
  text: string;
  segments: AssessmentSegment[];
  warnings: string[];
}
export interface Rubric {
  version: string;
  weights: Record<string, number>;
  minimum_dimensions: number;
  formula: string;
  limitations: string;
}
export interface Finding {
  id: string;
  category: string;
  severity: string;
  segment_id: string | null;
  start: number | null;
  end: number | null;
  page: number | null;
  message: string;
  evidence: string;
  suggestion: string;
  method: string;
}
export interface QualityDimension {
  key: string;
  label: string;
  status: "assessed" | "not_assessed";
  score: number | null;
  reason: string;
  checks: { criterion: string; met: boolean; evidence: string }[];
  review_checklist?: string[];
}
export interface ResultBase {
  status: string;
  content_hash: string;
  limitations: string[];
  excluded: { segment_id: string; kind: string; words: number }[];
  duration_seconds: number;
}
export interface IndicatorResult extends ResultBase {
  engine: "indicators";
  category: string;
  eligible_words: number;
  minimum_words: number;
  probability: null;
  confidence: null;
  out_of_distribution: string;
  features: Record<string, number>;
  segments: {
    segment_id: string; start: number; end: number; page: number; features: Record<string, number>;
    sentence_lengths: { start: number; end: number; words: number }[];
  }[];
  model: { version: string; calibration: string; evaluation_dataset: string | null };
  human_review_steps: string[];
}
export interface QualityResult extends ResultBase {
  engine: "quality";
  overall_score: number | null;
  assessed_dimensions: number;
  dimensions: QualityDimension[];
  findings: Finding[];
  rubric: Rubric;
  references: {
    title: string; doi: string | null; verification_status: string; verified_at: string | null;
    claim_support: string;
  }[];
  evidence_records: { claim_text: string; source_passage: string; locator: string; status: string }[];
}
export interface SimilarityResult extends ResultBase {
  engine: "similarity";
  eligible_words: number;
  matched_words: number;
  percent: number | null;
  reason: string | null;
  sources: {
    id: string; filename: string; source_id: string; project_id: string; sha256: string; pdf: boolean;
    source_words: number; matched_words: number; percent: number | null; passage_count: number;
    matches: {
      segment_id: string; page: number; start: number; end: number; words: number;
      source_page: number; source_start: number; source_end: number; excerpt: string;
    }[];
  }[];
}
export interface AssessmentJob {
  id: string;
  snapshot_id: string;
  engine: AssessmentEngine;
  engine_version: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  attempts: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  result: IndicatorResult | QualityResult | SimilarityResult | null;
  configuration: {
    excluded_segments: string[]; language: string; domain: string; document_type: string;
    required_sections: string[]; max_words: number | null; rubric: Rubric | null;
    comparison?: Omit<ComparisonInput, "document_ids"> & { excluded_documents: string[] };
  };
}
export interface SnapshotInput {
  project_id?: string;
  section_id?: string;
  version_id?: string;
  document_id?: string;
  rewrite_id?: string;
  text?: string;
  title?: string;
}
export interface AssessmentInput {
  run_key?: string;
  engines: AssessmentEngine[];
  comparison?: ComparisonInput;
  extraction_confirmed: true;
  excluded_segments: string[];
  language: string;
  domain: string;
  document_type: string;
  required_sections: string[];
  max_words?: number;
  rubric_version?: string;
}
export const assessmentsApi = {
  metadata: () => api.get<{ rubrics: Rubric[]; privacy: string; max_words: number; daily_jobs: number }>("/assessments/metadata"),
  capture: (body: SnapshotInput) => api.post<AssessmentSnapshot>("/assessments/snapshots", body),
  upload: (file: File, projectId?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    if (projectId) fd.append("project_id", projectId);
    return api.post<AssessmentSnapshot>("/assessments/uploads", fd);
  },
  history: (projectId?: string, offset = 0) =>
    api.get<SnapshotSummary[]>("/assessments/snapshots", { query: { project_id: projectId, offset, limit: 30 } }),
  snapshot: (id: string) => api.get<AssessmentSnapshot>(`/assessments/snapshots/${id}`),
  jobs: (id: string) => api.get<AssessmentJob[]>(`/assessments/snapshots/${id}/jobs`),
  submit: (id: string, body: AssessmentInput) =>
    api.post<AssessmentJob[]>(`/assessments/snapshots/${id}/jobs`, body),
  cancel: (id: string) => api.post<AssessmentJob>(`/assessments/jobs/${id}/cancel`),
  retry: (id: string) => api.post<AssessmentJob>(`/assessments/jobs/${id}/retry`),
  remove: (id: string) => api.del(`/assessments/snapshots/${id}`),
  feedback: (id: string, findingId: string, verdict: "helpful" | "incorrect") =>
    api.post(`/assessments/jobs/${id}/feedback`, { finding_id: findingId, verdict }),
  download: (id: string, format: "pdf" | "docx" | "json") =>
    api.blob(`/assessments/jobs/${id}/download`, { query: { format } }),
};
