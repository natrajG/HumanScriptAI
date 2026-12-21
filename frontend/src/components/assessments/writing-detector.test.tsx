import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { analyzeWriting, reportText } from "@/lib/writing-patterns";
import { DetectorPanel } from "./writing-detector";

describe("Browser writing detector", () => {
  it("counts each flagged sentence once and retains exact offsets", () => {
    const text = "  What does the question mean?\n\nIt inquires if names, addresses, emails, " +
      "survey answers, contact details and research data should be stored together or kept separately " +
      "when gathering personal information from all the participants in a study.";
    const report = analyzeWriting(text);
    expect(report.sentences).toHaveLength(2);
    expect(report.sentences[1].reasons.size).toBe(2);
    expect(report.percent).toBe(50);
    for (const s of report.sentences) expect(text.slice(s.start, s.start + s.text.length)).toBe(s.text);
    expect(reportText(report)).toContain("1 of 2 sentences flagged");
    expect(reportText(report)).toContain("Stock expression");
  });

  it("counts repeated wording across distinct sentences, not inside a single sentence", () => {
    const report = analyzeWriting("We store all the paper records in town. We store all the paper records in town. " +
      "We store several old records in town. Each record carries a date stamp.");
    expect(report.counts.get("opening")).toBe(3);
    expect(report.counts.get("ending")).toBe(3);
    expect(report.counts.get("phrase")).toBe(2);
    expect(report.counts.get("rhythm")).toBe(4);
    expect(analyzeWriting("I wrote it down and I wrote it down.").flagged).toBe(0);
  });

  it("supports checking, inspecting a sentence, editing and clearing", () => {
    render(<DetectorPanel />);
    const sample = "Which rules apply? It inquires if we need consent.";
    fireEvent.change(screen.getByLabelText("Your text"), { target: { value: sample } });
    fireEvent.click(screen.getByRole("button", { name: "Check text" }));
    expect(screen.getByText("50%")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Sentence 2,/ }));
    expect(screen.getByText(/common formula/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Your text")).toHaveValue(sample);
    expect(screen.queryByText("50%")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByLabelText("Your text")).toHaveValue("");
  });

  it("accepts 10,000 words but not 10,001", () => {
    render(<DetectorPanel />);
    const input = screen.getByLabelText("Your text");
    const check = screen.getByRole("button", { name: "Check text" });
    fireEvent.change(input, { target: { value: "word ".repeat(10000) } });
    expect(check).toBeEnabled();
    fireEvent.change(input, { target: { value: "word ".repeat(10001) } });
    expect(check).toBeDisabled();
  });
});
