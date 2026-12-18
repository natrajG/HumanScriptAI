import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { UpgradeModal } from "./upgrade-modal";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

let meData: { role: string } | undefined;
let usageData: { status: string | null } | undefined;
vi.mock("@/lib/api/auth", () => ({ useMe: () => ({ data: meData }) }));
vi.mock("@/lib/api/output", () => ({ useUsage: () => ({ data: usageData }) }));

describe("UpgradeModal", () => {
  beforeEach(() => {
    push.mockClear();
    window.sessionStorage.clear();
    meData = { role: "owner" };
    usageData = { status: "active" };
  });

  it("stays closed while the subscription is active", () => {
    render(<UpgradeModal />);
    expect(screen.queryByText("Your free trial has ended")).not.toBeInTheDocument();
  });

  it("prompts to upgrade once the trial has expired", async () => {
    usageData = { status: "expired" };
    render(<UpgradeModal />);
    expect(await screen.findByText("Your free trial has ended")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Choose a plan" }));
    expect(push).toHaveBeenCalledWith("/settings#billing");
  });

  it("also prompts when a subscription was canceled", async () => {
    usageData = { status: "canceled" };
    render(<UpgradeModal />);
    expect(await screen.findByText("Your free trial has ended")).toBeInTheDocument();
  });

  it("does not nag admins", () => {
    usageData = { status: "expired" };
    meData = { role: "admin" };
    render(<UpgradeModal />);
    expect(screen.queryByText("Your free trial has ended")).not.toBeInTheDocument();
  });

  it("only shows once per browser session", () => {
    window.sessionStorage.setItem("upgrade-modal-shown", "1");
    usageData = { status: "expired" };
    render(<UpgradeModal />);
    expect(screen.queryByText("Your free trial has ended")).not.toBeInTheDocument();
  });
});
