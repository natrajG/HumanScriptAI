import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { projectsApi } from "@/lib/api/projects";
import { outputApi } from "@/lib/api/output";
import type { SectionOut } from "@/lib/types";
import { AssistantTab } from "./assistant-tab";
import { RefinerTab } from "./refiner-tab";
import { ReviewCorrections } from "./quality-tab";
import { reviewRange, useSectionEditor, type SectionEditorController } from "./use-section-editor";
import { SectionEditorContext } from "./workspace-context";

const { start, refine } = vi.hoisted(() => ({ start: vi.fn(), refine: vi.fn() }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams("review=report") }));
vi.mock("@/lib/api/ai", () => ({
  useAIDecision: () => ({ mutate: vi.fn() }),
  useExtractRefineText: () => ({}),
  useRefine: () => ({ mutate: refine }),
}));
vi.mock("./use-ai-stream", () => ({
  useAIStream: () => ({
    start, reset: vi.fn(), state: {
      phase: "proposal", sources: [], proposal: {
        action: "paragraph", html: "<p>Added passage.</p>", ai_log_id: "log", word_count: 2,
        cited_keys: [], invalid_citation_labels: [], placeholders: [],
      },
    },
  }),
}));

const section: SectionOut = {
  id: "intro", project_id: "p", parent_id: null, key: "introduction", title: "Introduction", position: 1,
  guidance: null, author_notes: null, content_html: '<p>Original text <span data-cite="ref">[1]</span>.</p>',
  content_text: "Original text [@ref].", status: "drafted", word_target: 500, version: 1, origin: "author", updated_at: "",
};

afterEach(() => { vi.restoreAllMocks(); vi.clearAllMocks(); });

async function setup(refiner = false) {
  const user = userEvent.setup();
  let ctl: SectionEditorController;
  function Workspace() {
    ctl = useSectionEditor("p", section, true);
    return <SectionEditorContext.Provider value={ctl}>{refiner ? <RefinerTab /> : <AssistantTab />}</SectionEditorContext.Provider>;
  }
  const save = vi.spyOn(projectsApi, "updateSection").mockResolvedValue({ ...section, version: 2 });
  render(<QueryClientProvider client={new QueryClient()}><Workspace /></QueryClientProvider>);
  await waitFor(() => expect(ctl.editor).toBeTruthy());
  act(() => { ctl.editor?.commands.selectAll(); });
  return { user, save, controller: () => ctl };
}

it("uses selected text as context and appends without replacing the original citation", async () => {
  const { user, save } = await setup();
  await user.click(screen.getByText("Guided drafting"));
  expect(screen.queryByText("Survey questions")).not.toBeInTheDocument();
  await user.click(screen.getByLabelText("My study uses a survey"));
  await user.click(screen.getByText("Survey questions"));
  expect(start).toHaveBeenCalledWith("intro", expect.objectContaining({ survey_relevant: true }));
  await user.click(screen.getByText("Paragraph"));
  expect(start).toHaveBeenLastCalledWith("intro", { action: "paragraph", selection: section.content_text, instructions: null });
  expect(save).not.toHaveBeenCalled();
  await user.click(screen.getByText("Accept"));
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
  const change = save.mock.calls[0][1];
  expect(change.content_html).toMatch(/Original text .*data-cite="ref".*<\/p><p>Added passage\.<\/p>/);
  expect(change).toMatchObject({ base_version: 1, ai_log_id: "log", change_source: "ai_edit" });
});

it("does not apply a draft after the author changes the original", async () => {
  const { user, save, controller } = await setup();
  await user.click(screen.getByText("Guided drafting"));
  await user.click(screen.getByText("Paragraph"));
  act(() => { controller().editor?.commands.setContent("<p>New author text</p>", false); });
  await user.click(screen.getByText("Accept"));
  expect(save).not.toHaveBeenCalled();
  expect(controller().getText()).toBe("New author text");
});

it("requires the exact reviewed selection, preserves the citation and supports undo", async () => {
  const { controller, save } = await setup();
  const decide = vi.spyOn(projectsApi, "decideFinding").mockResolvedValue({ ...section,
    content_html: section.content_html.replace("Original", "Edited"), version: 2 });
  const accept = () => controller().decideFinding("review", 0, "accept", 1, "Original", "Edited");
  await act(accept);
  expect(decide).not.toHaveBeenCalled();
  const ed = controller().editor!;
  act(() => { ed.commands.setTextSelection(reviewRange(ed, "Original")!); });
  await act(accept);
  expect(controller().getText()).toBe("Edited text [@ref].");
  expect(save).not.toHaveBeenCalled();
  await act(accept);
  expect(decide).toHaveBeenCalledOnce();
  act(() => { ed.commands.undo(); });
  expect(controller().getText()).toBe(section.content_text);
  act(() => { ed.commands.setContent("<p>Repeated word</p><p>Repeated word</p>", false); });
  expect(reviewRange(ed, "Repeated")).toBeNull();
});

it("opens an anchored finding and rejects it without editing the manuscript", async () => {
  const user = userEvent.setup();
  const issue = { category: "grammar", severity: "minor", message: "Check tense", impact: "Meaning",
    uncertainty: "Check context", suggestion: "Revise wording", replacement: "Edited",
    anchors: [{ section_id: "intro", version: 1, start: 0, quote: "Original" }] };
  const review = { id: "report", section_id: null, kind: "coverage", created_at: "2026-01-01T00:00:00Z",
    summary: "Language", issues: [{ ...issue, severity: "minor" as const }], scores: {}, metrics: {
      manifest: [{ id: "intro", version: 1, title: "Introduction", hash: "h" }], status: "finished",
      batches: [], comparisons: [], stale: [], added: [], questions_changed: false,
    } };
  vi.spyOn(outputApi, "reviews").mockResolvedValue([review]);
  vi.spyOn(outputApi, "review").mockResolvedValue(review);
  const decide = vi.spyOn(projectsApi, "decideFinding").mockResolvedValue(section);
  const save = vi.spyOn(projectsApi, "updateSection");
  let ctl: SectionEditorController;
  function Workspace() {
    ctl = useSectionEditor("p", section, true);
    return <SectionEditorContext.Provider value={ctl}><ReviewCorrections /></SectionEditorContext.Provider>;
  }
  render(<QueryClientProvider client={new QueryClient()}><Workspace /></QueryClientProvider>);
  await user.click(await screen.findByText("Select passage"));
  await waitFor(() => expect(ctl.getSelection()?.text).toBe("Original"));
  await user.click(screen.getByText("Reject"));
  expect(decide).toHaveBeenCalledWith("intro", "report", 0, "reject", 1);
  await waitFor(() => expect(ctl.getText()).toBe(section.content_text));
  expect(save).not.toHaveBeenCalled();
});

it("uses the existing selection and terminology goals for Simplify", async () => {
  const { user } = await setup(true);
  await user.click(screen.getByText("Simplify"));
  await user.click(screen.getByText("Refine selection"));
  expect(refine).toHaveBeenCalledWith(expect.objectContaining({
    goals: ["clarity", "terminology"], text: section.content_text, instructions: expect.stringContaining("Simplify"),
  }), expect.anything());
});
