import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { OutlineInputs } from "./outline-inputs";

const candidate = { name: "Font", value: "Arial", page: 2, passage: "Use Arial for headings" };
vi.mock("@/lib/api/research", () => ({
  useDocuments: () => ({ data: [
    { id: "a", purpose: "notes", filename: "notes.txt", status: "ready" },
    { id: "b", purpose: "guidelines", filename: "guide.pdf", status: "ready", content_type: "application/pdf",
      outline_data: { warnings: [], candidates: [candidate] } },
    { id: "c", purpose: "draft", filename: "unpublished.docx", status: "ready" },
  ] }),
}));

it("keeps inputs optional and blocks conflicting requirements until resolved", async () => {
  const user = userEvent.setup();
  const start = vi.fn();
  render(<OutlineInputs projectId="p" onStart={start} loading={false} disabled={false} />);
  const run = screen.getByRole("button", { name: /Run outline/ });
  await user.click(run);
  expect(start).toHaveBeenCalledWith({ note_ids: [], confirmed_rules: [], manual_rules: [] });
  await user.click(screen.getByText(/Optional notes/));
  expect(screen.queryByText(/unpublished/)).not.toBeInTheDocument();
  await user.click(screen.getByLabelText(/Include notes/));
  await user.click(screen.getByLabelText(/Confirm Font: Arial/));
  expect(screen.getByText(/Page 2: Use Arial/)).toBeInTheDocument();
  const manual = screen.getByRole("textbox");
  await user.type(manual, "Font: Calibri");
  expect(run).toBeDisabled();
  await user.clear(manual);
  await user.type(manual, "Spacing: double");
  await user.click(run);
  expect(start).toHaveBeenLastCalledWith({
    note_ids: ["a"], confirmed_rules: [{ ...candidate, document_id: "b" }],
    manual_rules: [{ name: "Spacing", value: "double" }],
  });
});
