import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { HandoffPanel } from "./handoff-panel";

const preview = vi.fn();
const freeze = vi.fn();
const permissions = vi.fn();
vi.mock("@/hooks/use-can-edit", () => ({ useProjectPermissions: () => permissions() }));
vi.mock("@/lib/api/output", () => ({ outputApi: {
  previewPackage: (...args: unknown[]) => preview(...args),
  freezePackage: (...args: unknown[]) => freeze(...args),
} }));
vi.mock("@/lib/api/projects", () => ({
  useComments: () => ({ data: [
    { id: "c", body: "Verify methods", resolved: false, section_id: "s" },
    { id: "done", body: "Already resolved", resolved: true },
  ] }),
  useCommentMutations: () => ({ update: {} }),
}));

function setup(canEdit: boolean) {
  permissions.mockReturnValue({ canEdit, canComment: true });
  const refresh = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <HandoffPanel projectId="p" refresh={refresh} />
  </QueryClientProvider>);
  return refresh;
}

it("shows reviewers unresolved feedback without the package creation controls", async () => {
  setup(false);
  await userEvent.click(screen.getByText("Unresolved comments (1)"));
  expect(screen.getByText("Open section")).toHaveAttribute("href", "/projects/p/write?section=s");
  expect(screen.queryByText(/Already resolved/)).not.toBeInTheDocument();
  expect(screen.queryByText("Prepare a new package")).not.toBeInTheDocument();
});

it("invalidates the preview on selection changes and freezes only confirmed material", async () => {
  const user = userEvent.setup();
  const refresh = setup(true);
  preview.mockResolvedValue({
    preview_token: "snapshot", checklist: { revision: "rev", requirements: {}, sections: [], issues_by_category: {} },
    warnings: [], author_emails: [], manuscript_name: "manuscript.docx", manuscript: "Sample",
    files: { "references.bib": "Entry" },
  });
  freeze.mockResolvedValue({ id: "zip" });
  await user.click(screen.getByText("Prepare a new package"));
  await user.click(screen.getByText("Preview package"));
  expect(await screen.findByText("Freeze package")).toBeDisabled();
  await user.click(screen.getByLabelText("Prepare for anonymous review"));
  expect(screen.queryByText("Freeze package")).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Permissions"), "reviewed");
  await user.click(screen.getByText("Preview package"));
  await user.click(await screen.findByLabelText(/I checked the selected material/));
  await user.click(screen.getByText("Freeze package"));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(freeze).toHaveBeenCalledWith("p", {
    format: "docx", anonymous: true, decisions: { permissions: "reviewed" }, supplements: [],
  }, "snapshot");
  expect(screen.queryByText("Freeze package")).not.toBeInTheDocument();
});
