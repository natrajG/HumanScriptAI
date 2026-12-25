import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { ProjectOut, ResearchGap } from "@/lib/types";
import { PlanEditor } from "./plan-editor";

const mutate = vi.fn();
const gaps: ResearchGap[] = [
  { id: "a", status: "accepted", hypothesis: "Coverage varies", question: "Which period?", available: true, supporting_sources: ["s"] },
  { id: "b", status: "rejected", question: "Rejected?", available: true },
  { id: "c", status: "accepted", question: "Missing evidence?", available: false },
];
vi.mock("@/lib/api/projects", () => ({ useUpdateProject: () => ({ mutate, reset: vi.fn() }) }));
vi.mock("@/lib/api/research", () => ({
  useLiterature: () => ({ data: { gaps, rows: [{ source_id: "s", title: "Study", abstract: "Archive excerpt." }] } }),
}));

const project: ProjectOut = {
  id: "p", owner_id: "u", paper_type: "thesis", title: "Archive study", domain: "History", topic: "Oral records",
  venue: null, template: "thesis", target_word_count: 50000, objectives: [], research_questions: ["Original?"],
  keywords: [], problem_statement: null, research_gaps: gaps, citation_style: "apa", voice_profile: {},
  status: "draft", allow_paid_models: false, updated_at: "2026-01-01T00:00:00Z", created_at: "2026-01-01T00:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

it("stages only a supported, accepted question and saves the author's wording and gap link", async () => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  const user = userEvent.setup();
  render(<PlanEditor project={project} />);
  await user.click(screen.getByText("Edit plan"));
  await user.click(screen.getByText(/Study \(n.d.\)/));
  expect(screen.getByText("Archive excerpt.")).toBeVisible();
  const question = screen.getByLabelText("Candidate question");
  expect(question).toHaveValue("Which period?");
  await user.clear(question);
  await user.type(question, "Which archives cover 1920?");
  await user.click(screen.getByText("Add question to plan"));
  expect(mutate).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mutate).toHaveBeenCalledWith(expect.objectContaining({
    research_questions: ["Original?", "Which archives cover 1920?"],
    question_adoptions: { a: "Which archives cover 1920?" }, plan_base: project.updated_at,
  }), expect.anything()));
});
