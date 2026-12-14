import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { DiffView } from "./diff-view";

describe("DiffView", () => {
  it("renders insertions, deletions and unchanged text", () => {
    const { container } = render(
      <DiffView
        diff={[
          { op: "equal", text: "The method " },
          { op: "delete", text: "is very good" },
          { op: "insert", text: "improves accuracy by 4%" },
          { op: "equal", text: "." },
        ]}
      />,
    );
    const view = screen.getByTestId("diff-view");
    expect(view).toHaveTextContent("The method is very goodimproves accuracy by 4%.");
    expect(container.querySelector("ins")).toHaveTextContent("improves accuracy by 4%");
    expect(container.querySelector("del")).toHaveTextContent("is very good");
    expect(screen.getByText("1 insertion")).toBeInTheDocument();
    expect(screen.getByText("1 deletion")).toBeInTheDocument();
  });

  it("pluralises counts", () => {
    render(<DiffView diff={[{ op: "insert", text: "a" }, { op: "insert", text: "b" }]} />);
    expect(screen.getByText("2 insertions")).toBeInTheDocument();
    expect(screen.getByText("0 deletions")).toBeInTheDocument();
  });
});
