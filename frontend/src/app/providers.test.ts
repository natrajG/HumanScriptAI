import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import { BILLING_PATH, handleSubscriptionRequired, isSubscriptionRequired } from "./providers";

describe("subscription-required (402) handling", () => {
  it("identifies a 402 ApiError as subscription-required", () => {
    expect(isSubscriptionRequired(new ApiError(402, "Your free trial has ended."))).toBe(true);
    expect(isSubscriptionRequired(new ApiError(403, "Forbidden"))).toBe(false);
    expect(isSubscriptionRequired(new Error("boom"))).toBe(false);
  });

  it("navigates to the billing page on a 402 and reports it handled", () => {
    const navigate = vi.fn();
    const handled = handleSubscriptionRequired(new ApiError(402, "Your free trial has ended."), navigate);
    expect(handled).toBe(true);
    expect(navigate).toHaveBeenCalledWith(BILLING_PATH);
  });

  it("does not navigate for non-402 errors", () => {
    const navigate = vi.fn();
    const handled = handleSubscriptionRequired(new ApiError(500, "Server error"), navigate);
    expect(handled).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
  });
});
