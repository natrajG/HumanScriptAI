import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { DiscoveryDialog } from "@/components/projects/discovery-dialog";
import { SearchPanel } from "./search-panel";

const search = vi.fn();
afterEach(() => { vi.unstubAllGlobals(); });
vi.mock("@/lib/api/research", () => ({
  useSearch: () => ({ mutate: search }),
  useSourceMutations: () => ({ add: {} }),
}));

it("sends the displayed decade and only selected indexes in manual search", async () => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  const user = userEvent.setup();
  render(<SearchPanel projectId="p" canEdit />);
  const year = new Date().getFullYear();
  await user.type(screen.getByLabelText("Search scholarly literature"), "catalogues");
  await user.click(screen.getByRole("button", { name: /Last 10 years/ }));
  expect(screen.getByLabelText("From year")).toHaveValue(String(year - 9));
  expect(screen.getByLabelText("To year")).toHaveValue(String(year));
  await user.click(screen.getByLabelText("OpenAlex"));
  await user.click(screen.getByLabelText("arXiv"));
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(search).toHaveBeenCalledWith({
    query: "catalogues", providers: ["crossref"], library_only: false, year_from: year - 9, year_to: year, limit: 8,
  });
});

it("blocks reversed dates and never submits hidden indexes in library discovery", async () => {
  const user = userEvent.setup();
  const start = vi.fn();
  render(<DiscoveryDialog onStart={start} />);
  await user.click(screen.getByRole("button", { name: "Run discovery" }));
  await user.click(screen.getByLabelText("Included project sources only"));
  await user.type(screen.getByLabelText(/Search queries/), "archive{Enter}history");
  await user.type(screen.getByLabelText("From year"), "2021");
  await user.type(screen.getByLabelText("To year"), "2020");
  const submit = screen.getByRole("button", { name: "Start discovery" });
  expect(submit).toBeDisabled();
  await user.clear(screen.getByLabelText("To year"));
  await user.click(submit);
  expect(start).toHaveBeenCalledWith({
    queries: ["archive", "history"], providers: [], library_only: true, year_from: 2021, year_to: null, max_analyze: 12,
  });
});
