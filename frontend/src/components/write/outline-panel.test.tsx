import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { SectionOut } from "@/lib/types";
import { OutlinePanel } from "./outline-panel";

const create = vi.fn();
const reorder = vi.fn();
vi.mock("@/lib/api/projects", () => ({
  useSectionMutations: () => ({ create: { mutate: create }, reorder: { mutate: reorder }, update: {}, remove: {} }),
}));

function section(title: string, number: string, position: number, parent_id: string | null = null): SectionOut {
  return {
    id: title, key: title, title, number, position, parent_id, project_id: "p", guidance: null, author_notes: null,
    content_html: "", content_text: "", word_target: null, status: "empty", origin: "author", version: 1, updated_at: "",
  };
}

afterEach(() => vi.unstubAllGlobals());

it("creates children, protects populated chapters and moves only to valid destinations", async () => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  const user = userEvent.setup();
  const sections = [section("Methods", "1", 0), section("Data", "1.1", 1, "Methods"), section("Results", "2", 2)];
  render(<OutlinePanel projectId="p" sections={sections} loading={false} activeId={null} onSelect={vi.fn()} canEdit thesis />);
  const menu = () => user.click(screen.getByRole("button", { name: "Actions for Methods" }));
  await menu();
  expect(screen.getByText("Move subsections before deleting")).toHaveAttribute("aria-disabled", "true");
  await user.click(screen.getByText("Move down"));
  expect(reorder).toHaveBeenCalledWith({ section_ids: ["Results", "Data", "Methods"] });
  await menu();
  await user.click(screen.getByText(/Move to/));
  expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Top level (chapter)", "2 Results"]);
  await user.selectOptions(screen.getByRole("combobox"), "Results");
  await user.click(screen.getByText("Move section"));
  expect(reorder).toHaveBeenCalledWith({
    section_ids: ["Data", "Results", "Methods"], parents: { Methods: "Results" },
  }, expect.anything());
  await user.keyboard("{Escape}");
  await menu();
  await user.click(screen.getByText("Add subsection"));
  await user.type(screen.getByLabelText(/Title/), "Sampling");
  await user.click(screen.getByText("Save"));
  expect(create).toHaveBeenCalledWith({ title: "Sampling", parent_id: "Methods", word_target: null }, expect.anything());
});
