import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { CoveragePanel } from "./coverage-panel";

const review = vi.fn();
vi.mock("@/lib/api/output", () => ({
  useReviews: () => ({ data: [{ id: "report", created_at: "2026-01-02T00:00:00Z", summary: "Partial" }] }),
  outputApi: { review: (id: string) => review(id) },
}));

it("shows gaps, retries the selected report, and blocks retries after an edit", async () => {
  const user = userEvent.setup();
  const start = vi.fn();
  const metrics = {
    manifest: ["Introduction", "Methods", "Conclusion"].map((title, i) => ({
      title, id: String(i), version: 3, hash: "hash",
    })),
    status: "partial", stale: [], added: [], questions_changed: false, comparisons: [],
    batches: [{ section_id: "0", start: 0, end: 50, status: "reviewed" },
      { section_id: "2", start: 0, end: 10, status: "failed", error: "Invalid quote" }],
  };
  const issues = [{ category: "methods", message: "Check data", suggestion: "Identify dataset",
    anchors: [{ section_id: "0", version: 3, start: 5, quote: "Data" }] }];
  review.mockResolvedValueOnce({ metrics, issues }).mockResolvedValueOnce({
    metrics: { ...metrics, stale: ["0"] }, issues,
  });
  render(<QueryClientProvider client={new QueryClient()}>
    <CoveragePanel projectId="p" canRun running={false} start={start} />
  </QueryClientProvider>);
  expect(await screen.findByText("skipped (empty)")).toBeVisible();
  expect(screen.getByText("reviewed")).toBeVisible();
  expect(screen.getByText(/Characters 1–10: Invalid quote/)).toBeVisible();
  expect(screen.getByText(/Introduction · v3, character 6/)).toBeVisible();
  await user.click(screen.getByText(/Retry failed/));
  expect(start).toHaveBeenCalledWith({ mode: "coverage", retry_id: "report" });
  await user.click(screen.getByText("Check for changes"));
  expect(await screen.findByText(/Stale report/)).toBeVisible();
  expect(screen.queryByText(/Retry failed/)).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Review focus"), "custom");
  const run = screen.getByText("Review saved sections");
  expect(run).toBeDisabled();
  await user.type(screen.getByLabelText("Custom feedback instructions"), "Check the proof.");
  await user.click(run);
  expect(start).toHaveBeenLastCalledWith({ mode: "coverage", focus: "custom", instructions: "Check the proof." });
});
