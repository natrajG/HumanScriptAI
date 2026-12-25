"""Whitelist HTML sanitizer for rich-text editor content (defense in depth; TipTap also enforces a schema)."""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "sub", "sup", "code", "pre", "blockquote", "figure",
    "h1", "h2", "h3", "h4", "ul", "ol", "li", "span", "a", "table", "thead", "tbody", "tr", "th", "td", "hr", "mark",
}
VOID = {"br", "hr"}
ALLOWED_ATTRS = {
    "span": {"data-cite", "class", "data-placeholder", "data-xref"},
    "figure": {"data-asset"},
    "a": {"href", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "mark": {"data-color"},
    "p": {"style"},
}
DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "noscript", "template"}


def _safe_attr(tag: str, name: str, value: str | None) -> bool:
    if name not in ALLOWED_ATTRS.get(tag, set()) or value is None:
        return False
    if name in ("data-asset", "data-xref"):
        return bool(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value))
    if name == "href":
        v = value.strip().lower()
        return v.startswith(("http://", "https://", "mailto:", "#"))
    if name == "style":
        return all(part.split(":")[0].strip() == "text-align" for part in value.split(";") if part.strip())
    return True


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED_TAGS:
            return
        kept = "".join(f' {n}="{escape(v, quote=True)}"' for n, v in attrs if _safe_attr(tag, n, v))
        if tag == "a":
            kept += ' rel="noopener noreferrer"'
        self.out.append(f"<{tag}{kept}>")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1] == tag:
            self.stack.pop()
            self.out.append(f"</{tag}>")

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in ALLOWED_TAGS or tag in VOID or tag not in self.stack:
            return
        while self.stack:
            t = self.stack.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))


def sanitize_html(html: str) -> str:
    p = _Sanitizer()
    p.feed(html or "")
    p.close()
    p.out.extend(f"</{t}>" for t in reversed(p.stack))
    return "".join(p.out)


def replace_review_text(html: str, before: str, after: str) -> str:
    """Replace one literal text run, never attributes, citation chips, code or links."""
    class Replacement(_Sanitizer):
        matches = 0

        def handle_data(self, data):
            if not self.skip and not set(self.stack).intersection({"span", "code", "pre", "a"}):
                self.matches += data.count(before)
                data = data.replace(before, after)
            super().handle_data(data)

    parser = Replacement()
    parser.feed(html)
    parser.close()
    if parser.matches != 1 or parser.stack:
        raise ValueError("Select one plain-text passage without citations or mixed formatting")
    return "".join(parser.out)
