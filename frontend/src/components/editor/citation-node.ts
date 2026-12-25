import { Node, mergeAttributes } from "@tiptap/core";

declare module "@tiptap/core" {
  interface Commands<ReturnType> {
    citation: {
      /** Insert an inline citation chip for one or more reference cite keys. */
      insertCitation: (keys: string[], label?: string, trailingSpace?: boolean) => ReturnType;
    };
  }
}

export function citationLabel(keys: string[]): string {
  return `[${keys.join(", ")}]`;
}

/**
 * Inline atom node preserving backend citation markup:
 *   <span data-cite="key1,key2" class="citation">[n]</span>
 * `cite` holds the comma-separated keys; `label` keeps the visible text so HTML round-trips unchanged.
 */
export const Citation = Node.create({
  name: "citation",
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,
  draggable: false,

  addAttributes() {
    return {
      cite: {
        default: "",
        parseHTML: (el) => el.getAttribute("data-cite") ?? "",
        renderHTML: (attrs) => ({ "data-cite": attrs.cite }),
      },
      label: {
        default: null,
        parseHTML: (el) => el.textContent || null,
        renderHTML: () => ({}),
      },
    };
  },

  parseHTML() {
    return [{ tag: "span[data-cite]", priority: 100 }];
  },

  renderHTML({ node, HTMLAttributes }) {
    const keys = String(node.attrs.cite || "").split(",").map((k) => k.trim()).filter(Boolean);
    const label = (node.attrs.label as string | null) || citationLabel(keys);
    return ["span", mergeAttributes(HTMLAttributes, { class: "citation" }), label];
  },

  renderText({ node }) {
    const keys = String(node.attrs.cite || "").split(",").filter(Boolean);
    return (node.attrs.label as string | null) || citationLabel(keys);
  },

  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement("span");
      const keys = String(node.attrs.cite || "").split(",").map((k) => k.trim()).filter(Boolean);
      dom.className = "citation";
      dom.setAttribute("data-cite", node.attrs.cite);
      dom.setAttribute("contenteditable", "false");
      dom.setAttribute("title", `Cites: ${keys.join(", ")}`);
      dom.setAttribute("aria-label", `Citation ${keys.join(", ")}`);
      dom.textContent = (node.attrs.label as string | null) || citationLabel(keys);
      return { dom };
    };
  },

  addCommands() {
    return {
      insertCitation:
        (keys, label, trailingSpace = true) =>
        ({ commands }) => {
          const clean = keys.map((k) => k.trim()).filter(Boolean);
          if (!clean.length) return false;
          return commands.insertContent([
            { type: this.name, attrs: { cite: clean.join(","), label: label ?? citationLabel(clean) } },
            ...(trailingSpace ? [{ type: "text", text: " " }] : []),
          ]);
        },
    };
  },
});
