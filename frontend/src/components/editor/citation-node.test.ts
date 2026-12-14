import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import { manuscriptExtensions } from "./extensions";
import { citeTextToHtml, docToCiteText } from "./text-convert";

let editor: Editor | null = null;
afterEach(() => {
  editor?.destroy();
  editor = null;
});

function make(content: string) {
  editor = new Editor({ extensions: manuscriptExtensions(), content });
  return editor;
}

describe("citation node", () => {
  it("preserves data-cite spans through an HTML round-trip", () => {
    const html = '<p>Transformers dominate NLP <span data-cite="vaswani2017,devlin2019" class="citation">[1, 2]</span>.</p>';
    const ed = make(html);
    const out = ed.getHTML();
    expect(out).toContain('data-cite="vaswani2017,devlin2019"');
    expect(out).toContain('class="citation"');
    expect(out).toContain("[1, 2]");
    // Re-parse the output: stays stable.
    const ed2 = new Editor({ extensions: manuscriptExtensions(), content: out });
    expect(ed2.getHTML()).toBe(out);
    ed2.destroy();
  });

  it("stores citations as atomic inline nodes", () => {
    const ed = make('<p>A <span data-cite="k1" class="citation">[k1]</span> B</p>');
    const types: string[] = [];
    ed.state.doc.descendants((n) => {
      types.push(n.type.name);
    });
    expect(types).toContain("citation");
    expect(docToCiteText(ed.state.doc)).toBe("A [@k1] B");
  });

  it("insertCitation command inserts a chip", () => {
    const ed = make("<p>Claim</p>");
    ed.commands.setTextSelection(ed.state.doc.content.size - 1);
    ed.commands.insertCitation(["smith2020"]);
    expect(ed.getHTML()).toMatch(/<span[^>]*data-cite="smith2020"[^>]*class="citation"|<span[^>]*class="citation"[^>]*data-cite="smith2020"/);
  });

  it("converts cite-text back to citation HTML", () => {
    const html = citeTextToHtml("Result holds [@a,b].\n\nSecond paragraph.");
    const ed = make(html);
    expect(ed.getHTML()).toContain('data-cite="a,b"');
    expect(docToCiteText(ed.state.doc)).toContain("[@a, @b]");
  });
});
