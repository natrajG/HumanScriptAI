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
  model?: string;
  score?: number;
  verdict?: "pass" | "needs_improvement";
  issues?: string[];
  suggestions?: string[];
  error?: string;
}

export interface SectionQuality {
  status: "ok" | "unavailable" | "disabled" | "stale" | "retained";
  score?: number;
  scores?: QualityScores;
  passed?: boolean;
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
}

export interface RewriteJob {
  id: string;
  filename: string;
  mode: "full" | "light";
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
  create: (file: File, mode: "full" | "light") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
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
