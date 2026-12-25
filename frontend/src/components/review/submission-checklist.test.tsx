import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { SubmissionPanel } from "./submission-checklist";

const judgment = vi.fn();
vi.mock("@/lib/api/output", () => ({
  outputApi: {
    judgment: (...args: unknown[]) => judgment(...args),
    checklist: async () => ({
      revision: "saved", layout: "Thesis", style: "apa", verified: 1, references: 2, mapped: 1,
      sections: [{ id: "s", title: "Methods", version: 2, words: 80, coverage: "stale", batches: 0 }],
      rules: [], review: { status: "finished", stale: true },
      judgment: { outcome: "reviewed", date: "2026-01-01", note: "Previous note", stale: true },
      issues: [
        { group: "Citations", message: "Missing", target: "write", key: "s" },
        { group: "Citations", message: "Unverified", target: "reference", key: "a+b" },
        { group: "Citations", message: "Check claim", target: "evidence", key: "c" },
      ],
      indicators: [{ id: "j", snapshot_id: "a", title: "First draft" }],
    }),
  },
}));

function panel(canReview: boolean) {
  render(<QueryClientProvider client={new QueryClient()}>
    <SubmissionPanel projectId="p" canReview={canReview} />
  </QueryClientProvider>);
}

it("links to the affected records and shows viewers the outdated judgment without editing", async () => {
  const user = userEvent.setup();
  panel(false);
  expect(await screen.findByText(/Outdated review/)).toBeVisible();
  expect(screen.queryByText("Record my scientific review")).not.toBeInTheDocument();
  await user.click(screen.getByText("Citations (3)"));
  await user.click(screen.getByText("Writing indicators and recorded AI use"));
  expect(screen.getByText("Missing")).toHaveAttribute("href", "/projects/p/write?section=s");
  expect(screen.getByText("Unverified")).toHaveAttribute("href", "/projects/p/references?cite=a%2Bb");
  expect(screen.getByText("Check claim")).toHaveAttribute("href", "/projects/p/references?claim=c");
  expect(screen.getByText("First draft")).toHaveAttribute("href", "/projects/p/assessments?snapshot=a&job=j");
});

it("requires a human note and sends the displayed revision", async () => {
  const user = userEvent.setup();
  panel(true);
  await user.click(await screen.findByText("Record my scientific review"));
  const revise = screen.getByText("Revision needed");
  expect(revise).toBeDisabled();
  await user.type(screen.getByLabelText("Scientific review note"), "Check design.");
  await user.click(revise);
  expect(judgment).toHaveBeenCalledWith("p", { revision: "saved", outcome: "revise", note: "Check design." });
});
