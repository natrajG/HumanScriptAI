"""Minimal, safe HTML (TipTap output) -> block model converter.

Citations are stored in the editor as <span data-cite="citeKey">…</span>; they are resolved to
numbered or author-year markers only at render/export time so reordering never breaks numbering.
"""

from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser


@dataclass
class Inline:
    text: str = ""
    bold: bool = False
    italic: bool = False
    code: bool = False
    cite: list[str] | None = None  # cite keys
    xref: str | None = None


@dataclass
class Block:
    kind: str  # h | p | ul | ol | quote | code
    level: int = 0
    inlines: list[Inline] = field(default_factory=list)
    items: list[list[Inline]] = field(default_factory=list)
    asset: str | None = None


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.cur: list[Inline] | None = None
        self.marks = {"bold": 0, "italic": 0, "code": 0}
        self.list_stack: list[Block] = []
        self.cite_depth = 0
        self.block_kind: str | None = None

    def _ensure(self):
        if self.cur is None:
            self.cur = []
            if not self.list_stack:
                self.blocks.append(Block("p", inlines=self.cur))
            else:
                self.list_stack[-1].items.append(self.cur)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "figure" and a.get("data-asset"):
            self.cur = None
            self.blocks.append(Block("asset", asset=a["data-asset"]))
        elif tag == "span" and a.get("data-xref"):
            self._ensure()
            self.cur.append(Inline("[Cross-reference]", xref=a["data-xref"]))
            self.cite_depth += 1
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.cur = []
            self.blocks.append(Block("h", level=int(tag[1]), inlines=self.cur))
        elif tag == "p":
            if self.list_stack:
                if self.cur is None:
                    self.cur = []
                    self.list_stack[-1].items.append(self.cur)
            else:
                self.cur = []
                self.blocks.append(Block("quote" if self.block_kind == "quote" else "p", inlines=self.cur))
        elif tag in ("ul", "ol"):
            b = Block(tag)
            self.blocks.append(b)
            self.list_stack.append(b)
            self.cur = None
        elif tag == "li":
            self.cur = []
            self.list_stack[-1].items.append(self.cur) if self.list_stack else None
        elif tag == "blockquote":
            self.block_kind = "quote"
        elif tag == "pre":
            self.cur = []
            self.blocks.append(Block("code", inlines=self.cur))
            self.marks["code"] += 1
        elif tag in ("strong", "b"):
            self.marks["bold"] += 1
        elif tag in ("em", "i"):
            self.marks["italic"] += 1
        elif tag == "code":
            self.marks["code"] += 1
        elif tag == "br":
            self._ensure()
            self.cur.append(Inline(" "))
        elif tag == "span" and a.get("data-cite"):
            self._ensure()
            keys = [k.strip() for k in a["data-cite"].split(",") if k.strip()]
            self.cur.append(Inline(cite=keys))
            self.cite_depth += 1

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li"):
            self.cur = None
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self.cur = None
        elif tag == "blockquote":
            self.block_kind = None
        elif tag == "pre":
            self.marks["code"] -= 1
            self.cur = None
        elif tag in ("strong", "b"):
            self.marks["bold"] = max(0, self.marks["bold"] - 1)
        elif tag in ("em", "i"):
            self.marks["italic"] = max(0, self.marks["italic"] - 1)
        elif tag == "code":
            self.marks["code"] = max(0, self.marks["code"] - 1)
        elif tag == "span" and self.cite_depth:
            self.cite_depth -= 1

    def handle_data(self, data):
        if self.cite_depth:
            return  # marker text inside citation spans is regenerated at render time
        if not data.strip() and self.cur is None:
            return
        self._ensure()
        self.cur.append(Inline(data, bold=self.marks["bold"] > 0, italic=self.marks["italic"] > 0,
                               code=self.marks["code"] > 0))


def parse_html(html: str) -> list[Block]:
    p = _Parser()
    p.feed(html or "")
    p.close()
    out = []
    for b in p.blocks:
        if b.kind in ("ul", "ol"):
            b.items = [it for it in b.items if any(i.text.strip() or i.cite for i in it)]
            if b.items:
                out.append(b)
        elif b.asset or any(i.text.strip() or i.cite for i in b.inlines):
            out.append(b)
    return out


def inline_plain(inlines: list[Inline], cite_fmt=lambda keys: "[@" + ",".join(keys) + "]") -> str:
    return re.sub(r"\s+", " ", "".join(cite_fmt(i.cite) if i.cite else i.text for i in inlines)).strip()


def html_to_text(html: str) -> str:
    """Plain text used for metrics/search. Paragraphs separated by blank lines; cites as [@key]."""
    parts = []
    for b in parse_html(html):
        if b.asset:
            parts.append("[Figure or table]")
        elif b.kind in ("ul", "ol"):
            parts.extend(inline_plain(it) for it in b.items)
        else:
            parts.append(inline_plain(b.inlines))
    return "\n\n".join(p for p in parts if p)


def cite_keys_in_order(html: str) -> list[str]:
    keys: list[str] = []
    for m in re.finditer(r'data-cite="([^"]+)"', html or ""):
        for k in m.group(1).split(","):
            k = k.strip()
            if k and k not in keys:
                keys.append(k)
    return keys


def text_to_html(text: str) -> str:
    """Convert model output (light markdown, [@key] cites) to safe editor HTML."""
    out: list[str] = []
    lines = text.replace("\r\n", "\n").split("\n")
    para: list[str] = []
    list_items: list[str] = []
    list_tag = None

    def inline(s: str) -> str:
        s = htmllib.escape(s, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\[@([\w:\-., ;@]+)\]",
                   lambda m: '<span data-cite="{0}" class="citation">[{0}]</span>'.format(
                       ",".join(k.strip().lstrip("@") for k in re.split(r"[;,]", m.group(1)) if k.strip())), s)
        return s

    def flush_para():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    def flush_list():
        nonlocal list_tag
        if list_items:
            out.append(f"<{list_tag}>" + "".join(f"<li><p>{inline(i)}</p></li>" for i in list_items)
                       + f"</{list_tag}>")
            list_items.clear()
        list_tag = None

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
            continue
        if m := re.match(r"^(#{1,4})\s+(.*)$", line):
            flush_para()
            flush_list()
            out.append(f"<h{min(4, len(m.group(1)) + 1)}>{inline(m.group(2))}</h{min(4, len(m.group(1)) + 1)}>")
            continue
        if m := re.match(r"^[-*\u2022]\s+(.*)$", line):
            flush_para()
            if list_tag not in (None, "ul"):
                flush_list()
            list_tag = "ul"
            list_items.append(m.group(1))
            continue
        if m := re.match(r"^\d+[.)]\s+(.*)$", line):
            flush_para()
            if list_tag not in (None, "ol"):
                flush_list()
            list_tag = "ol"
            list_items.append(m.group(1))
            continue
        flush_list()
        para.append(line)
    flush_para()
    flush_list()
    return "".join(out)
