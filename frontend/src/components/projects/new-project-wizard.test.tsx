import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NewProjectWizard } from "./new-project-wizard";

const create = vi.fn().mockResolvedValue({ id: "new-thesis" });
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/api/projects", () => ({ useCreateProject: () => ({ mutateAsync: create }) }));
vi.mock("@/lib/api/output", () => ({
  useTemplates: () => ({ data: [
    { key: "thesis", name: "Thesis layout", citation_style: "flexible", columns: 1 },
    { key: "ieee", name: "IEEE Conference", citation_style: "ieee", columns: 2 },
  ] }),
}));

afterEach(() => vi.unstubAllGlobals());

it("creates a 100,000-word thesis without a venue and rejects larger targets", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  Element.prototype.hasPointerCapture ||= () => false;
  Element.prototype.scrollIntoView ||= vi.fn();
  render(<NewProjectWizard />);
  await user.click(screen.getByRole("combobox", { name: "Document type" }));
  await user.click(await screen.findByRole("option", { name: "Full thesis / dissertation" }));
  await user.type(screen.getByLabelText(/Working title/), "Oral history");
  await user.type(screen.getByLabelText(/Research domain/), "History");
  await user.type(screen.getByLabelText(/Topic & scope/), "An analysis of oral histories");
  const next = () => user.click(screen.getByRole("button", { name: "Continue" }));
  await next();
  expect(screen.queryByText("IEEE Conference")).not.toBeInTheDocument();
  const target = screen.getByLabelText(/Target word count/);
  await user.clear(target);
  await user.type(target, "100001");
  await next();
  expect(await screen.findByText("Maximum 100,000 words")).toBeVisible();
  await user.clear(target);
  await user.type(target, "100000");
  for (let step = 1; step < 5; step++) await next();
  await user.click(screen.getByRole("button", { name: "Create project" }));
  expect(create).toHaveBeenCalledWith(expect.objectContaining({
    paper_type: "thesis", template: "thesis", target_word_count: 100000, venue: null,
  }));
});
