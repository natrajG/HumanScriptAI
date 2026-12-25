import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { DraftImportDialog } from "./draft-import-dialog";

const { upload, draftPreview, importDraft } = vi.hoisted(() => ({
  upload: vi.fn(), draftPreview: vi.fn(), importDraft: vi.fn(),
}));
vi.mock("@/lib/api/research", () => ({
  useDocuments: () => ({ data: [
    { id: "d", filename: "Pasted draft.txt", purpose: "draft", status: "ready", created_at: "2026-01-01" },
    { id: "s", filename: "Study.txt", purpose: "evidence", status: "ready" },
  ] }),
  researchApi: { upload, draftPreview, importDraft },
}));

it("saves paste as a draft and imports only after the author reviews and corrects the mapping", async () => {
  const user = userEvent.setup();
  upload.mockResolvedValue({ id: "d" });
  draftPreview.mockResolvedValue({
    warnings: ["Review original formatting."], citations: ["[1]"], figures: ["Figure 1"],
    sections: [{ title: "Chapter", level: 1, text: "One [1]" }, { title: "Detail", level: 1, text: "Two" }],
  });
  importDraft.mockResolvedValue({ section_ids: ["a", "b"] });
  render(<QueryClientProvider client={new QueryClient()}>
    <DraftImportDialog projectId="p" thesis />
  </QueryClientProvider>);
  await user.click(screen.getByText("Import draft"));
  expect(screen.queryByText(/Study.txt/)).not.toBeInTheDocument();
  await user.type(screen.getByLabelText(/paste your manuscript/), "Chapter\nOne\nDetail\nTwo");
  await user.click(screen.getByText("Save pasted draft"));
  expect(upload).toHaveBeenCalledWith("p", expect.any(File), { purpose: "draft", styleConsent: false });
  await user.click(await screen.findByText("Preview draft"));
  expect(await screen.findByText("Review original formatting.")).toBeInTheDocument();
  expect(importDraft).not.toHaveBeenCalled();
  const submit = screen.getByText("Import as new sections");
  const level = screen.getByLabelText("Section 2 level");
  await user.selectOptions(level, "3");
  expect(submit).toBeDisabled();
  await user.selectOptions(level, "2");
  await user.type(screen.getByLabelText("Section 2 title"), " amended");
  await user.click(submit);
  await waitFor(() => expect(importDraft).toHaveBeenCalledWith("p", "d", [
    { title: "Chapter", level: 1, text: "One [1]" }, { title: "Detail amended", level: 2, text: "Two" },
  ]));
});
