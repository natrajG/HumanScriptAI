import { Editor } from "@tiptap/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { manuscriptExtensions } from "@/components/editor/extensions";
import { docToCiteText } from "@/components/editor/text-convert";
import { api } from "@/lib/api/client";
import { CitationSearch, citationTarget } from "./citation-search";

let editor: Editor;
vi.mock("./workspace-context", () => ({
  useSectionEditorContext: () => ({
    editor, section: { project_id: "p" }, canEdit: true,
    getSelection: () => ({ text: docToCiteText(editor.state.doc, editor.state.selection.from, editor.state.selection.to) }),
  }),
}));

afterEach(() => {
  editor.destroy();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it.each([true, false])("preserves the search selection and inserts only a chip (library: %s)", async (library) => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  editor = new Editor({ extensions: manuscriptExtensions(), content: "<p>Claim. More.</p>" });
  editor.commands.setTextSelection({ from: 1, to: 7 });
  const post = vi.spyOn(api, "post").mockResolvedValueOnce({
    records: [{ title: "A study", authors: [], abstract: "Study details", provider: "crossref",
      in_library: library, source_id: library ? "s" : null }], errors: {}, undated: [],
  });
  if (!library) post.mockResolvedValueOnce({ id: "s" });
  post.mockResolvedValueOnce({ cite_key: "study2021", formatted: "Raw bibliography" });
  const user = userEvent.setup();
  render(<QueryClientProvider client={new QueryClient()}><CitationSearch /></QueryClientProvider>);
  await user.click(screen.getByText("Search papers and cite"));
  await user.click(screen.getByText("Use selected text"));
  expect(screen.getByLabelText("Search scholarly literature")).toHaveValue("Claim.");
  expect(post).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Search" }));
  await user.click(await screen.findByText("Abstract"));
  expect(screen.getByText("Study details")).toBeVisible();
  editor.commands.setTextSelection(12);
  await user.click(screen.getByRole("button", { name: library ? "Cite" : "Add & cite" }));
  await waitFor(() => expect(docToCiteText(editor.state.doc)).toBe("Claim [@study2021]. More."));
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    "/projects/p/search", ...library ? [] : ["/projects/p/sources"], "/sources/s/reference",
  ]);
});

it("does not insert at stale offsets when the manuscript changes", () => {
  editor = new Editor({ extensions: manuscriptExtensions(), content: "<p>Before.</p>" });
  const insert = citationTarget(editor);
  editor.commands.setContent("<p>Revised.</p>");
  expect(insert("old")).toBe(false);
  expect(editor.getHTML()).toBe("<p>Revised.</p>");
});
