import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AssessmentJob, QualityResult } from "@/lib/api/assessments";
import { AssessmentReport } from "./assessment-report";
import { snapshotSlice } from "./assessment-workspace";

vi.mock("@/lib/api/assessments", () => ({ assessmentsApi: { feedback: vi.fn(), download: vi.fn() } }));

const result: QualityResult = {
  engine: "quality", status: "completed", content_hash: "abc", limitations: ["No scientific truth claim"],
  excluded: [], duration_seconds: 0.1, overall_score: null, assessed_dimensions: 1,
  rubric: { version: "v1", weights: { language: 1 }, minimum_dimensions: 4, formula: "met / assessed", limitations: "" },
  dimensions: [{ key: "methodology", label: "Methodology", status: "not_assessed", score: null, checks: [],
    reason: "Needs expert review" }],
  findings: [{ id: "f1", category: "language", severity: "minor", start: 2, end: 12, segment_id: "p1", page: 1,
    message: "Long sentence", evidence: "Some words", suggestion: "Review the clauses", method: "deterministic" }],
  references: [], evidence_records: [],
};
const job: AssessmentJob = {
  id: "j1", snapshot_id: "s1", engine: "quality", engine_version: "v1", status: "succeeded", progress: 100,
  attempts: 1, error: null, created_at: "2026-01-01", finished_at: "2026-01-01", result,
  configuration: { excluded_segments: [], language: "en", domain: "", document_type: "paper",
    required_sections: [], max_words: null, rubric: result.rubric },
};

describe("Independent assessment reports", () => {
  it("shows missing dimensions without inventing an overall score and navigates exact findings", () => {
    const locate = vi.fn();
    render(<AssessmentReport job={job} tab="quality" onLocate={locate} onRefresh={vi.fn()} />);
    expect(screen.getByText(/Not assessed overall/)).toBeInTheDocument();
    expect(screen.getByText("Methodology: Not assessed")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Show passage (page 1)"));
    expect(locate).toHaveBeenCalledWith({ start: 2, end: 12, segmentId: "p1" });
    expect(screen.getByText("PDF report")).toBeInTheDocument();
  });
  it("keeps failure distinct from a successful report", () => {
    render(<AssessmentReport job={{ ...job, status: "failed", error: "Worker unavailable", result: null }}
      tab="quality" onLocate={vi.fn()} onRefresh={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Worker unavailable");
    expect(screen.queryByText("PDF report")).not.toBeInTheDocument();
    expect(screen.getByText("Retry assessment")).toBeInTheDocument();
  });
  it("does not imply metadata proves claim support", () => {
    render(<AssessmentReport job={job} tab="citations" onLocate={vi.fn()} onRefresh={vi.fn()} />);
    expect(screen.getByText(/Metadata verification is not full-text claim verification/)).toBeInTheDocument();
  });
  it("maps Python code-point offsets correctly after supplementary Unicode", () => {
    expect(snapshotSlice("A😀example", 2, 9)).toBe("example");
  });
});
