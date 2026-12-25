import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EditorContent } from "@tiptap/react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import type { AssetVersion } from "@/lib/api/assets";
import { projectsApi } from "@/lib/api/projects";
import type { SectionOut } from "@/lib/types";
import { MarkdownPreview } from "@/components/export/markdown-preview";
import { AssetPicker, placeAsset } from "./asset-picker";
import * as renderer from "./diagram";
import { diagramSvg, parseSteps } from "./diagram";
import { emptyDiagram } from "./diagram-editor";
import { SectionEditorContext } from "./workspace-context";
import { useSectionEditor, type SectionEditorController } from "./use-section-editor";

const table: AssetVersion = {
  id: "11111111-1111-4111-8111-111111111111", asset_id: "22222222-2222-4222-8222-222222222222",
  version: 1, kind: "table", rows: [["Year", "Count"], ["2026", "42"]], caption: "Sample counts",
  alt: "Annual counts", origin: "Field notes", disclosure: "", permission: "Owned", attribution: "",
  approved: true, section_id: "s", label: "Table 1",
};
const revised = { ...table, id: "33333333-3333-4333-8333-333333333333", version: 2,
  caption: "Corrected counts", rows: [["Year", "Count"], ["2026", "43"]], section_id: null };
const section: SectionOut = {
  id: "s", project_id: "p", key: "methods", title: "Methods", position: 1, parent_id: null,
  content_html: `<p>See <span data-xref="${table.asset_id}"></span>.</p><figure data-asset="${table.id}"></figure>`,
  content_text: "See [Cross-reference].\n\n[Figure or table]", guidance: null, author_notes: null,
  status: "drafted", word_target: null, version: 2, origin: "author", updated_at: "",
};
afterEach(() => { vi.restoreAllMocks(); });

it("builds only the supplied steps and exports labels as XML text, not markup", () => {
  expect(() => parseSteps("A -> -> B")).toThrow();
  expect(() => parseSteps("A\nB\nC\nD\nE\nF\nG")).toThrow();
  const steps = parseSteps("A & B -> <script>test</script>\nReview");
  const svg = diagramSvg({ ...emptyDiagram, steps, layout: "vertical", ratio: "4:3" });
  const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
  expect(doc.querySelector("parsererror, script, image, foreignObject")).toBeNull();
  expect(doc.documentElement.getAttribute("height")).toBe("1200");
  expect(doc.documentElement.textContent).toBe("A & B<script>test</script>Review");
  expect(doc.querySelectorAll("path")).toHaveLength(4);
});

it("requires fresh verification after changing a diagram relationship", async () => {
  vi.spyOn(api, "get").mockResolvedValue([]);
  const post = vi.spyOn(api, "post").mockResolvedValue({ id: "saved", version: 1 });
  vi.spyOn(renderer, "diagramPng").mockResolvedValue(new File(["render"], "diagram.png", { type: "image/png" }));
  function Workspace() {
    const ctl = useSectionEditor("p", section, true);
    return <SectionEditorContext.Provider value={ctl}><AssetPicker /></SectionEditorContext.Provider>;
  }
  const user = userEvent.setup();
  render(<QueryClientProvider client={new QueryClient()}><Workspace /></QueryClientProvider>);
  await user.click(screen.getByText("Figures & tables"));
  await user.click(await screen.findByText("Create diagram"));
  await user.type(screen.getByRole("textbox", { name: /Describe a flow/ }), "Screen -> Review");
  await user.click(screen.getByText("Build diagram"));
  expect(screen.getByLabelText("Step 2")).toHaveValue("Review");
  const approve = screen.getByRole("checkbox");
  const save = screen.getByText("Save version");
  expect(save).toBeDisabled();
  await user.click(approve);
  expect(save).toBeEnabled();
  expect(screen.getByText("Download SVG")).toBeVisible();
  await user.selectOptions(screen.getByRole("combobox", { name: "Arrow 1" }), "reverse");
  expect(approve).not.toBeChecked();
  expect(save).toBeDisabled();
  expect(screen.queryByText("Download SVG")).toBeNull();
  await user.click(approve);
  await user.type(screen.getByLabelText("Caption *"), "Screening");
  await user.type(screen.getByLabelText("Alternative text *"), "Review precedes screening");
  await user.type(screen.getByLabelText("Origin or source *"), "Author");
  await user.click(save);
  await waitFor(() => expect(post).toHaveBeenCalledOnce());
  const body = post.mock.calls[0][1];
  if (!(body instanceof FormData)) throw new Error("Expected multipart upload");
  expect(body.get("file")).toMatchObject({ name: "diagram.png", type: "image/png" });
  expect(JSON.parse(String(body.get("metadata")))).toMatchObject({
    approved: true, kind: "figure", diagram: { steps: [
      { label: "Screen", arrow: "reverse" }, { label: "Review", arrow: "none" },
    ] },
  });
});

it("shows pinned content and replaces the placement without breaking the logical reference", async () => {
  vi.spyOn(api, "get").mockResolvedValue([revised, table]);
  const save = vi.spyOn(projectsApi, "updateSection").mockResolvedValue({ ...section, version: 3 });
  let ctl: SectionEditorController;
  function Workspace() {
    ctl = useSectionEditor("p", section, true);
    return <SectionEditorContext.Provider value={ctl}>
      <AssetPicker /><EditorContent editor={ctl.editor} />
    </SectionEditorContext.Provider>;
  }
  const user = userEvent.setup();
  render(<QueryClientProvider client={new QueryClient()}><Workspace /></QueryClientProvider>);
  expect(await screen.findByText("42")).toBeVisible();
  expect(screen.getByText("Table 1")).toBeVisible();
  expect(await ctl!.applyAI({ html: "<p>New text</p>", changeSource: "ai_edit", aiLogId: null })).toBe(false);
  await user.click(screen.getByText("Figures & tables"));
  await user.click(await screen.findByText(/Table 1 · v2 · Corrected counts/));
  await user.click(screen.getByText("Apply this version"));
  await waitFor(() => expect(screen.getByText("43")).toBeVisible());
  await act(async () => { await ctl.flush(); });
  const html = save.mock.calls[0][1].content_html;
  expect(html).toContain(`data-asset="${revised.id}"`);
  expect(html).not.toContain(table.id);
  expect(html).toContain(`data-xref="${table.asset_id}"`);
  expect(ctl!.getText()).toBe(section.content_text);
  act(() => {
    const editor = ctl.editor!;
    editor.commands.setTextSelection(1);
    expect(placeAsset(editor, table, [table, revised], true)).toBe(true);
  });
  expect(ctl!.editor?.getHTML().match(/data-xref/g)).toHaveLength(2);
});

it("previews generated PNGs and tables without loading external image URLs", () => {
  render(<MarkdownPreview content={"![Chart](data:image/png;base64,AAAA)\n\n![Remote](https://example.org/a.png)\n\n| Year |\n| --- |\n| 2026 |"} />);
  expect(screen.getByAltText("Chart")).toHaveAttribute("src", "data:image/png;base64,AAAA");
  expect(screen.getByAltText("Remote")).not.toHaveAttribute("src");
  expect(screen.getByRole("cell")).toHaveTextContent("2026");
});
