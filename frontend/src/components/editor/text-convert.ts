import type { Node as PMNode } from "@tiptap/pm/model";

const OBJ = "\uFFFC";

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function citeMarker(node: PMNode): string {
  const keys = String(node.attrs.cite || "").split(",").map((k) => k.trim()).filter(Boolean);
  return keys.length ? `[@${keys.join(", @")}]` : "";
}

/**
 * Plain text for a document range in the backend's convention: blocks separated by blank lines and
 * citations written as [@key] markers so the model (and the refiner's citation check) can keep them.
 */
export function docToCiteText(doc: PMNode, from = 0, to = doc.content.size): string {
  const blocks: string[] = [];
  doc.nodesBetween(from, to, (node, pos) => {
    if (node.type.name === "assetBlock") {
      blocks.push("[Figure or table]");
      return false;
    }
    if (!node.isTextblock) return true;
    let line = "";
    node.forEach((child, offset) => {
      const start = pos + 1 + offset;
      const end = start + child.nodeSize;
      if (end <= from || start >= to) return;
      if (child.isText) {
        const a = Math.max(from, start) - start;
        const b = Math.min(to, end) - start;
        line += (child.text ?? "").slice(a, b);
      } else if (child.type.name === "citation") {
        line += citeMarker(child);
      } else if (child.type.name === "assetRef") {
        line += "[Cross-reference]";
      } else if (child.type.name === "hardBreak") {
        line += " ";
      }
    });
    if (line.trim()) blocks.push(line.trim());
    return false;
  });
  return blocks.join("\n\n");
}

function inline(s: string): string {
  let out = escapeHtml(s);
  out = out.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)/g, "<em>$1</em>");
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\[@([\w:\-., ;@]+)\]/g, (_m, inner: string) => {
    const keys = inner.split(/[;,]/).map((k) => k.trim().replace(/^@/, "")).filter(Boolean);
    return `<span data-cite="${keys.join(",")}" class="citation">[${keys.join(",")}]</span>`;
  });
  return out;
}

/** Inverse of docToCiteText (mirrors the backend text_to_html): light markdown + [@key] → editor HTML. */
export function citeTextToHtml(text: string): string {
  const out: string[] = [];
  let para: string[] = [];
  let items: string[] = [];
  let listTag: "ul" | "ol" | null = null;
  const flushPara = () => {
    if (para.length) out.push(`<p>${inline(para.join(" "))}</p>`);
    para = [];
  };
  const flushList = () => {
    if (items.length && listTag) out.push(`<${listTag}>${items.map((i) => `<li><p>${inline(i)}</p></li>`).join("")}</${listTag}>`);
    items = [];
    listTag = null;
  };
  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trim();
    const bullet = /^[-*•]\s+(.*)$/.exec(line);
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line);
    const heading = /^#{2,4}\s+(.*)$/.exec(line);
    if (!line) {
      flushPara();
      flushList();
    } else if (heading) {
      flushPara();
      flushList();
      out.push(`<h3>${inline(heading[1])}</h3>`);
    } else if (bullet || numbered) {
      flushPara();
      const tag = bullet ? "ul" : "ol";
      if (listTag && listTag !== tag) flushList();
      listTag = tag;
      items.push((bullet ?? numbered)![1]);
    } else {
      flushList();
      para.push(line);
    }
  }
  flushPara();
  flushList();
  return out.join("");
}

/** Finds the document range of `needle` inside a single textblock (atoms count as one object char). */
export function findTextRange(doc: PMNode, needle: string): { from: number; to: number } | null {
  const target = needle.trim();
  if (!target) return null;
  let found: { from: number; to: number } | null = null;
  doc.descendants((node, pos) => {
    if (found) return false;
    if (!node.isTextblock) return true;
    let text = "";
    const map: number[] = [];
    node.forEach((child, offset) => {
      const start = pos + 1 + offset;
      if (child.isText) {
        const t = child.text ?? "";
        for (let i = 0; i < t.length; i++) map.push(start + i);
        text += t;
      } else {
        map.push(start);
        text += OBJ;
      }
    });
    const idx = text.indexOf(target);
    if (idx >= 0) {
      const last = idx + target.length - 1;
      found = { from: map[idx], to: map[last] + 1 };
    }
    return false;
  });
  return found;
}
