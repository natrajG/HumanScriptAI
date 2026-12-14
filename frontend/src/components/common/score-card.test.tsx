import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ScoreCard } from "./score-card";

const wrap = (ui: React.ReactElement) => render(<TooltipProvider>{ui}</TooltipProvider>);

describe("ScoreCard", () => {
  it.each([
    [88, "good"],
    [62, "fair"],
    [31, "poor"],
  ])("score %d has tone %s", (score, tone) => {
    wrap(<ScoreCard label="Clarity" score={score} />);
    const card = screen.getByTestId("score-card");
    expect(card).toHaveAttribute("data-tone", tone);
    expect(card).toHaveAccessibleName(`Clarity: ${score} out of 100`);
  });

  it("renders a dash when no score is available", () => {
    wrap(<ScoreCard label="Citations" score={null} />);
    expect(screen.getByTestId("score-card")).toHaveAttribute("data-tone", "none");
    expect(screen.getByText("—")).toBeInTheDocument();
  });

  it("shows delta vs previous and a criteria button", () => {
    wrap(<ScoreCard label="Overall" score={80.4} previous={72} criteria="Weighted mean" />);
    expect(screen.getByText("80")).toBeInTheDocument();
    expect(screen.getByText("+8")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "How Overall is scored" })).toBeInTheDocument();
  });
});
