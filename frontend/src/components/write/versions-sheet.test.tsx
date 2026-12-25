import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { VersionsSheet } from "./versions-sheet";

vi.mock("./workspace-context", () => ({
  useSectionEditorContext: () => ({
    section: { id: "s", project_id: "p", title: "Methods", content_html: "Last save" },
    editor: { getHTML: () => "Live draft" }, version: 3, canEdit: false,
  }),
}));
vi.mock("@/lib/api/projects", () => ({
  useVersions: () => ({ data: [{ id: "previous", version: 2, change_source: "author" }] }),
  useVersion: () => ({ data: { version: 2, content_html: "Previous draft" } }),
  useRestoreVersion: () => ({}),
}));
vi.mock("@/components/editor/manuscript-preview", () => ({
  ManuscriptPreview: ({ html }: { html: string }) => <p>{html}</p>,
}));

afterEach(() => { vi.unstubAllGlobals(); });

it("compares history with the current editor without granting restore access", async () => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  const user = userEvent.setup();
  render(<VersionsSheet open onOpenChange={vi.fn()} />);
  await user.click(screen.getByText("v2"));
  await user.click(screen.getByText("Compare with editor"));
  expect(screen.getByText("Previous draft")).toBeVisible();
  expect(screen.getByText("Live draft")).toBeVisible();
  expect(screen.queryByText("Restore")).not.toBeInTheDocument();
  await user.click(screen.getByText("Single view"));
  expect(screen.queryByText("Live draft")).not.toBeInTheDocument();
});
