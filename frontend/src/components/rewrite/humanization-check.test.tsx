import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RewriteSection } from "@/lib/api/rewrite";
import { HumanizationCheck } from "./humanization-check";

function section(index: number, rewritten: string, naturalness: number): RewriteSection {
  return {
    index, heading: `Part ${index}`, rewritten, original: "Original", status: "done", verbatim: false, chunks: [],
    quality: { status: "ok", scores: { naturalness, clarity: 95, flow: 90, meaning_preserved: 95, citation_integrity: 100 } },
  };
}

describe("Check Humanization", () => {
  it("weights naturalness by draft length, shows coverage and links to the same draft", () => {
    const sections: RewriteSection[] = [
      section(0, "One", 60), section(1, "Two more words", 100),
      { ...section(2, "Unchanged", 100), kept_original: true },
      { ...section(3, "References", 100), verbatim: true },
      { ...section(4, "Edited", 80), quality: { status: "stale" } },
    ];
    render(<HumanizationCheck job={{ id: "abc", sections }} />);
    fireEvent.click(screen.getByRole("button", { name: "Check Humanization" }));
    expect(screen.getByText("Naturalness: 90/100")).toBeVisible();
    expect(screen.getByText(/2 of 4 editable/)).toBeVisible();
    expect(screen.getByText("Part 1")).toHaveAttribute("href", "#sec-1");
    expect(screen.getByText(/View sentence highlights/)).toHaveAttribute("href", "/ai-detector?rewrite=abc");
  });

  it("does not invent a rating if no current review is available", () => {
    render(<HumanizationCheck job={{ id: "abc", sections: [{ ...section(0, "Edited", 80), quality: undefined }] }} />);
    fireEvent.click(screen.getByRole("button", { name: "Check Humanization" }));
    expect(screen.getByText("Naturalness score unavailable")).toBeVisible();
  });
});
