import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { RunOut } from "@/lib/types";
import { OutlineProposal } from "./outline-proposal";

const applyOutline = vi.fn();
vi.mock("@/lib/api/research", () => ({ researchApi: { applyOutline: (...args: unknown[]) => applyOutline(...args) } }));

const run: RunOut = {
  id: "run", project_id: "thesis", workflow: "outline", status: "succeeded", params: {}, progress: [],
  error: null, attempts: 1, created_at: "", finished_at: null,
  result: { proposal: {
    plan: { objectives: ["Compare archives"], keywords: ["Archives"] },
    existing: [
      { key: "intro", title: "Introduction", guidance: "Set scope", generated: true },
      { key: "approved", title: "Approved chapter", guidance: null, generated: false },
    ],
    additions: [
      { key: "limits", title: "Limitations", placement: "Before conclusion", guidance: "Bound claims", generated: false },
    ],
  } },
};

it("does not apply on close and submits only approved changes with edited titles", async () => {
  const user = userEvent.setup();
  render(<QueryClientProvider client={new QueryClient()}><OutlineProposal run={run} canEdit /></QueryClientProvider>);
  await user.click(screen.getByText("Review proposal"));
  expect(screen.getByText(/Apply selected changes/)).toBeDisabled();
  expect(screen.getByText("Keep unchanged: Approved chapter")).toBeInTheDocument();
  await user.click(screen.getByText("Close without applying"));
  expect(applyOutline).not.toHaveBeenCalled();
  await user.click(screen.getByText("Review proposal"));
  await user.click(screen.getByLabelText(/Compare archives/));
  await user.click(screen.getByLabelText(/Add AI guidance/));
  await user.click(screen.getByLabelText("Add Limitations"));
  const title = screen.getByLabelText("Title for Limitations");
  await user.clear(title);
  expect(screen.getByText(/Apply selected changes/)).toBeDisabled();
  await user.type(title, "Scope and limits");
  await user.click(screen.getByText(/Apply selected changes/));
  await waitFor(() => expect(applyOutline).toHaveBeenCalledWith("thesis", "run", {
    plan_fields: ["objectives"], guidance_keys: ["intro"], additions: { limits: "Scope and limits" },
  }));
});
