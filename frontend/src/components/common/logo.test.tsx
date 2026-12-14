import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Logo } from "./logo";

describe("Logo", () => {
  it.each(["sm", "md", "lg"] as const)("uses a square mark and readable wordmark at %s size", (size) => {
    const { container } = render(<Logo size={size} />);
    expect(screen.getByRole("img", { name: "HumanScriptAI" })).toBeInTheDocument();
    expect(screen.getByText("HumanScript")).toBeInTheDocument();
    const mark = container.querySelector("img");
    expect(mark).toHaveAttribute("src", "/brand/humanscriptai-mark.svg");
    expect(mark).toHaveAttribute("width", "48");
    expect(mark).toHaveAttribute("height", "48");
    expect(mark).toHaveAttribute("alt", "");
    expect(container.textContent).not.toContain("HHumanScript");
  });

  it("keeps the brand accessible when collapsed without displaying the wordmark", () => {
    render(<Logo compact />);
    expect(screen.getByRole("img", { name: "HumanScriptAI" })).toBeInTheDocument();
    expect(screen.queryByText("HumanScript")).not.toBeInTheDocument();
  });
});
