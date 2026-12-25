"""Paper exporters: Markdown, LaTeX (+BibTeX, zipped), DOCX, PDF, BibTeX."""

from __future__ import annotations

import base64
import io
import re
import zipfile
from dataclasses import dataclass, field, replace
from xml.sax.saxutils import escape as xml_escape

from PIL import Image as PILImage

from app.services.assets import PLACEMENT, XREF, Visual, labels_for
from app.services.citations.formatting import format_reference, in_text_marker, to_bibtex
from app.services.export.html_blocks import Block, Inline, cite_keys_in_order, parse_html
from app.services.export.templates import Template, get_template, heading_label
from app.services.section_tree import MANUAL_LISTS, PRELIMINARIES, UNNUMBERED


@dataclass
class AuthorInfo:
    name: str
    affiliation: str | None = None
    email: str | None = None


@dataclass
class SectionDoc:
    key: str
    title: str
    html: str
    number: str | None = None

    @property
    def level(self) -> int:
        return self.number.count(".") + 1 if self.number else 1

    def heading(self, template: Template, index: int) -> str:
        if template.key == "thesis" and self.key in UNNUMBERED:
            return self.title
        prefix = f"{self.number} " if self.number else heading_label(template, index)
        return prefix + self.title


@dataclass
class PaperDoc:
    title: str
    authors: list[AuthorInfo]
    abstract_html: str
    keywords: list[str]
    sections: list[SectionDoc]
    references: list  # Reference ORM objects or RefLike
    template_key: str
    citation_style: str
    ai_disclosure: str | None = None
    warnings: list[str] = field(default_factory=list)
    thesis_profile: dict[str, str] | None = None
    abstract_title: str = "Abstract"
    references_title: str = "References"
    references_html: str = ""
    visuals: dict[str, Visual] = field(default_factory=dict)

    def label(self, target: str) -> str:
        return self.labels.get(target, "[Unplaced figure or table]")

    def legend(self, item: Visual) -> str:
        return item.legend(self.label(item.asset_id))

    def export_warnings(self, fmt: str) -> list[str]:
        if self.template.key != "thesis":
            return self.warnings
        notices = {
            "docx": "In Word, right-click Contents and choose Update Field > Update entire table.",
            "pdf": "Check page breaks and symbols. Standard PDF fonts may not cover all languages.",
            "latex": "Run LuaLaTeX at least twice. Heading numbers, citations and bibliography are static; "
                     "references.bib is for interchange. Check fonts and long lines.",
        }
        return [*self.warnings, notices[fmt]] if fmt in notices else self.warnings

    def title_details(self) -> list[str]:
        details = []
        for key in ("degree", "department", "institution", "supervisors", "submission_date"):
            if value := (self.thesis_profile or {}).get(key):
                details.append(("Supervisors: " if key == "supervisors" else "") + value)
        return details

    def section_groups(self) -> tuple[list[SectionDoc], list[SectionDoc], list[SectionDoc]]:
        """Thesis pages before contents, main text, then appendices after the bibliography."""
        if self.template.key != "thesis":
            return [], self.sections, []
        front = [s for s in self.sections if s.key in PRELIMINARIES]
        if self.abstract_html:
            front.append(SectionDoc("abstract", self.abstract_title, self.abstract_html))
        elif self.keywords:
            front.append(SectionDoc("keywords", "Keywords", ""))
        front.sort(key=lambda s: PRELIMINARIES.index(s.key))
        body = [s for s in self.sections if s.key not in PRELIMINARIES and s.key != "thesis_appendices"]
        if self.placed:
            lists = {s.key: s for s in body if s.key in MANUAL_LISTS}
            for kind in ("figure", "table"):
                key = f"thesis_{kind}s"
                entries = [f"<p>{self.label(v.asset_id)}: {xml_escape(v.details.caption)}</p>"
                           for v in self.placed.values() if v.kind == kind]
                if entries:
                    section = lists.get(key, SectionDoc(key, f"List of {kind}s", ""))
                    lists[key] = replace(section, html=section.html + "".join(entries))
            body = [lists[k] for k in MANUAL_LISTS if k in lists] + [s for s in body if s.key not in lists]
        body = [s for s in body if s.key not in MANUAL_LISTS or s.html.strip()]
        return front, body, [s for s in self.sections if s.key == "thesis_appendices"]

    def __post_init__(self):
        self.template: Template = get_template(self.template_key)
        self.placed: dict[str, Visual] = {}
        order: list[str] = []
        front, body, appendices = self.section_groups()
        parts = [s.html for s in front + body] + [self.references_html] + [s.html for s in appendices]
        if self.template.key != "thesis":
            parts.insert(0, self.abstract_html)
        versions = [v for html in parts for v in PLACEMENT.findall(html)]
        self.labels = labels_for(versions, self.visuals)
        for version in versions:
            item = self.visuals.get(version)
            if not item:
                self.warnings.append("A placed figure or table version is unavailable.")
                continue
            self.placed[version] = item
            label = self.label(item.asset_id)
            if item.kind == "figure" and not item.image:
                self.warnings.append(f"{label}: image file missing. Restore the file before submission.")
            if not item.details.approved or not item.details.permission:
                self.warnings.append(f"{label}: check author approval and permission before submission.")
            if item.image:
                with PILImage.open(io.BytesIO(item.image)) as picture:
                    if picture.width < (450 if self.template.columns == 2 else 900):
                        self.warnings.append(f"{label}: low pixel width ({picture.width}px). Check print readability.")
        if any(key not in self.labels for html in parts for key in XREF.findall(html)):
            self.warnings.append("Unplaced figure or table cross-reference. Check the manuscript.")
        for html in parts:
            for k in cite_keys_in_order(html):
                if k not in order:
                    order.append(k)
        by_key = {r.cite_key: r for r in self.references}
        missing = [k for k in order if k not in by_key]
        if missing:
            self.warnings.append(f"Citations without a reference entry: {', '.join(missing)}")
        cited = [by_key[k] for k in order if k in by_key]
        uncited = [r for r in self.references if r.cite_key not in order]
        if uncited:
            self.warnings.append(f"{len(uncited)} reference(s) are never cited in the text.")
        if self.citation_style == "apa":
            cited = sorted(cited + uncited, key=lambda r: ((r.authors[0].split()[-1] if r.authors else r.title)
                                                           .lower(), r.year or 0))
            self.ordered_refs = cited
        else:
            self.ordered_refs = cited + uncited
        self.numbers = {r.cite_key: i + 1 for i, r in enumerate(self.ordered_refs)}
        unverified = [r.cite_key for r in self.ordered_refs if getattr(r, "verification_status", "verified")
                      not in ("verified",)]
        if unverified:
            self.warnings.append(f"{len(unverified)} reference(s) not verified: {', '.join(unverified[:8])}")

    def marker(self, keys: list[str]) -> str:
        refs = [(k, self.numbers.get(k)) for k in keys]
        if self.citation_style == "apa":
            by_key = {r.cite_key: r for r in self.ordered_refs}
            parts = [in_text_marker("apa", 0, by_key[k]).strip("()") if n else "[?]" for k, n in refs]
            if not any(n for _, n in refs):
                return "[?]"
            return f"({'; '.join(parts)})" if parts else "[?]"
        nums = sorted(n for _, n in refs if n)
        labels = [str(n) for n in nums]
        if len(nums) < len(refs):
            labels.append("?")
        return "[" + ", ".join(labels) + "]" if labels else "[?]"

    def formatted_references(self) -> list[str]:
        numbered = self.citation_style != "apa"
        return [format_reference(r, self.citation_style, i + 1 if numbered else None)
                for i, r in enumerate(self.ordered_refs)]


# ------------------------------------------------------------------ Markdown

def _md_inline(doc: PaperDoc, inl: list[Inline]) -> str:
    out = []
    for i in inl:
        if i.xref:
            out.append(doc.label(i.xref))
            continue
        if i.cite:
            out.append(doc.marker(i.cite))
            continue
        t = i.text
        if i.code:
            t = f"`{t}`"
        if i.bold and t.strip():
            t = f"**{t}**"
        if i.italic and t.strip():
            t = f"*{t}*"
        out.append(t)
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()


def _md_visual(doc: PaperDoc, version: str) -> str:
    item = doc.placed.get(version)
    if not item:
        return "[Missing figure or table]"
    legend = doc.legend(item)
    if item.kind == "figure":
        if not item.image:
            return f"[Missing image] {legend}"
        alt = re.sub(r"([\\\[\]])", r"\\\1", item.details.alt)
        return f"![{alt}](data:image/png;base64,{base64.b64encode(item.image).decode()})\n\n{legend}"
    rows = ["| " + " | ".join(cell.replace("|", r"\|") for cell in row) + " |" for row in item.details.rows]
    rows.insert(1, "|" + " --- |" * len(item.details.rows[0]))
    return legend + "\n\n" + "\n".join(rows)


def _md_blocks(doc: PaperDoc, blocks: list[Block], base_level: int) -> list[str]:
    out = []
    for b in blocks:
        if b.asset:
            out.append(_md_visual(doc, b.asset))
        elif b.kind == "h":
            out.append("#" * min(6, base_level + b.level - 1) + " " + _md_inline(doc, b.inlines))
        elif b.kind in ("ul", "ol"):
            out.append("\n".join((f"{n + 1}. " if b.kind == "ol" else "- ") + _md_inline(doc, it)
                                 for n, it in enumerate(b.items)))
        elif b.kind == "quote":
            out.append("> " + _md_inline(doc, b.inlines))
        elif b.kind == "code":
            out.append("```\n" + "".join(i.text for i in b.inlines) + "\n```")
        else:
            out.append(_md_inline(doc, b.inlines))
    return out


def to_markdown(doc: PaperDoc) -> bytes:
    lines = [f"# {doc.title}", ""]
    front, body, appendices = doc.section_groups()
    if doc.authors:
        lines.append(", ".join(a.name + (f" ({a.affiliation})" if a.affiliation else "") for a in doc.authors))
        lines.append("")
    if doc.template.key == "thesis":
        for detail in doc.title_details():
            lines += [detail, ""]
        for s in front:
            if s.key == "keywords":
                lines += ["**Keywords:** " + ", ".join(doc.keywords), ""]
                continue
            lines += [f"## {s.title}", "", *_md_blocks(doc, parse_html(s.html), 3), ""]
            if s.key == "abstract" and doc.keywords:
                lines += ["**Keywords:** " + ", ".join(doc.keywords), ""]
        lines += ["## Contents", "", "*Page numbers are available in paginated formats.*", ""]
    elif doc.abstract_html:
        lines += ["**Abstract** \u2014 " + " ".join(_md_blocks(doc, parse_html(doc.abstract_html), 3)), ""]
    if doc.keywords and doc.template.key != "thesis":
        lines += [f"**{doc.template.keywords_label}:** " + ", ".join(doc.keywords), ""]
    for idx, s in enumerate(body, start=1):
        lines += ["#" * min(6, s.level + 1) + " " + s.heading(doc.template, idx), ""]
        lines += [p + "\n" for p in _md_blocks(doc, parse_html(s.html), s.level + 2)]
    if doc.ai_disclosure:
        lines += ["## Declaration of AI Assistance", "", doc.ai_disclosure, ""]
    lines += [f"## {doc.references_title}", "", *_md_blocks(doc, parse_html(doc.references_html), 3)]
    lines += [r + "\n" for r in doc.formatted_references()]
    for s in appendices:
        lines += [f"## {s.title}", "", *_md_blocks(doc, parse_html(s.html), 3)]
    return "\n".join(lines).encode()


# ------------------------------------------------------------------ LaTeX

_TEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
        "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex_escape(s: str) -> str:
    return "".join(_TEX.get(c, c) for c in s)


def _tex_inline(doc: PaperDoc, inl: list[Inline]) -> str:
    out = []
    for i in inl:
        if i.xref:
            out.append(tex_escape(doc.label(i.xref)))
            continue
        if i.cite:
            if doc.template.key == "thesis":
                out.append(tex_escape(doc.marker(i.cite)))
            else:
                out.append("~\\cite{" + ",".join(i.cite) + "}")
            continue
        t = tex_escape(i.text)
        if i.code:
            t = f"\\texttt{{{t}}}"
        if i.bold and t.strip():
            t = f"\\textbf{{{t}}}"
        if i.italic and t.strip():
            t = f"\\emph{{{t}}}"
        out.append(t)
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()


def _tex_visual(doc: PaperDoc, version: str) -> str:
    item = doc.placed.get(version)
    if not item:
        return "[Missing figure or table]"
    lines = [r"\begin{center}"]
    if item.kind == "figure":
        lines.append(r"\includegraphics[width=\linewidth,height=0.65\textheight,keepaspectratio]"
                     f"{{assets/{version}.png}}" if item.image else "[Missing image]")
    else:
        width = len(item.details.rows[0])
        spec = f"*{{{width}}}{{p{{\\dimexpr\\linewidth/{width}-2\\tabcolsep\\relax}}}}"
        lines.append(r"\small")
        lines.append("\\begin{tabular}{" + spec + r"}\hline")
        for row in item.details.rows:
            lines.append(" & ".join("{" + tex_escape(cell) + "}" for cell in row) + r" \\\hline")
        lines.append(r"\end{tabular}")
    lines.extend([r"\par " + tex_escape(doc.legend(item)), r"\end{center}"])
    return "\n".join(lines)


def _tex_blocks(doc: PaperDoc, blocks: list[Block]) -> str:
    out = []
    for b in blocks:
        if b.asset:
            out.append(_tex_visual(doc, b.asset))
        elif b.kind == "h":
            cmd = "subsection" if b.level <= 3 else "subsubsection"
            if doc.template.key == "thesis":
                cmd += "*"
            out.append(f"\\{cmd}{{{_tex_inline(doc, b.inlines)}}}")
        elif b.kind in ("ul", "ol"):
            env = "itemize" if b.kind == "ul" else "enumerate"
            items = "\n".join(f"  \\item {_tex_inline(doc, it)}" for it in b.items)
            out.append(f"\\begin{{{env}}}\n{items}\n\\end{{{env}}}")
        elif b.kind == "quote":
            out.append(f"\\begin{{quote}}{_tex_inline(doc, b.inlines)}\\end{{quote}}")
        elif b.kind == "code" and doc.template.key == "thesis":
            code = "".join(i.text for i in b.inlines)
            out.append("\\begin{quote}\\ttfamily\n" + "\n\n".join(map(tex_escape, code.splitlines()))
                       + "\n\\end{quote}")
        elif b.kind == "code":
            out.append("\\begin{verbatim}\n" + "".join(i.text for i in b.inlines) + "\n\\end{verbatim}")
        else:
            out.append(_tex_inline(doc, b.inlines))
    return "\n\n".join(out)


def _tex_authors(doc: PaperDoc) -> str:
    t = doc.template
    if t.key == "ieee":
        blocks = []
        for a in doc.authors:
            lines = [f"\\IEEEauthorblockN{{{tex_escape(a.name)}}}"]
            aff = " \\\\ ".join(tex_escape(x) for x in (a.affiliation, a.email) if x)
            if aff:
                lines.append(f"\\IEEEauthorblockA{{{aff}}}")
            blocks.append("\n".join(lines))
        return "\\author{" + "\n\\and\n".join(blocks) + "}"
    if t.key == "acm":
        out = []
        for a in doc.authors:
            out.append(f"\\author{{{tex_escape(a.name)}}}")
            if a.affiliation:
                out.append(f"\\affiliation{{\\institution{{{tex_escape(a.affiliation)}}}}}")
            if a.email:
                out.append(f"\\email{{{tex_escape(a.email)}}}")
        return "\n".join(out)
    if t.key == "springer":
        names = " \\and ".join(tex_escape(a.name) for a in doc.authors)
        affs = " \\and ".join(tex_escape(a.affiliation or "") for a in doc.authors)
        return f"\\author{{{names}}}\n\\institute{{{affs}}}"
    if t.key == "elsevier":
        return "\n".join(
            f"\\author{{{tex_escape(a.name)}}}" + (f"\n\\affiliation{{organization={{{tex_escape(a.affiliation)}}}}}"
                                                     if a.affiliation else "") for a in doc.authors)
    return "\\author{" + " \\and ".join(tex_escape(a.name) for a in doc.authors) + "}"


def _thesis_latex(doc: PaperDoc) -> str:
    front, body, appendices = doc.section_groups()
    lines = [
        r"\documentclass[12pt,a4paper]{report}", r"\setcounter{tocdepth}{5}", r"\emergencystretch=3em",
        r"\begin{document}", r"\pagenumbering{arabic}", r"\thispagestyle{empty}",
        r"\begin{center}", r"{\LARGE\bfseries " + tex_escape(doc.title) + r"\par}\bigskip",
    ]
    for author in doc.authors:
        lines.append(tex_escape(", ".join(filter(None, [author.name, author.affiliation]))) + r"\par")
    lines.extend(tex_escape(detail) + r"\par" for detail in doc.title_details())
    lines.append(r"\end{center}")

    def heading(title: str, level: int = 1):
        commands = ("chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph")
        cmd = commands[min(level, len(commands)) - 1]
        label = tex_escape(title)
        # The saved outline supplies numbers, including levels deeper than native report headings.
        lines.append(f"\\{cmd}*{{{label}}}\\addcontentsline{{toc}}{{{cmd}}}{{{label}}}")
        if level >= 5:
            lines.append(r"\mbox{}\par")

    for s in front:
        heading(s.title)
        lines.append(_tex_blocks(doc, parse_html(s.html)))
        if s.key in ("abstract", "keywords") and doc.keywords:
            prefix = r"\textbf{Keywords:} " if s.key == "abstract" else ""
            lines.append(prefix + tex_escape(", ".join(doc.keywords)))
    lines.append(r"\tableofcontents")
    for idx, s in enumerate(body, 1):
        heading(s.heading(doc.template, idx), s.level)
        lines.append(_tex_blocks(doc, parse_html(s.html)))
    if doc.ai_disclosure:
        heading("Declaration of AI Assistance")
        lines.append(tex_escape(doc.ai_disclosure))
    heading(doc.references_title)
    lines.append(_tex_blocks(doc, parse_html(doc.references_html)))
    lines.append(r"\begingroup\raggedright\setlength{\parskip}{0.5em}")
    for ref in doc.formatted_references():
        parts = tex_escape(ref).split("*")
        lines.append(r"\noindent " + "".join(f"\\emph{{{p}}}" if i % 2 else p for i, p in enumerate(parts)))
    lines.append(r"\par\endgroup")
    for s in appendices:
        heading(s.title)
        lines.append(_tex_blocks(doc, parse_html(s.html)))
    lines.append(r"\end{document}")
    return "\n\n".join(lines) + "\n"


def to_latex(doc: PaperDoc) -> tuple[str, str]:
    t = doc.template
    if t.key == "thesis":
        tex = _thesis_latex(doc)
        if doc.placed:
            tex = tex.replace(r"\begin{document}", "\\usepackage{graphicx}\n\\begin{document}", 1)
        return tex, to_bibtex_file(doc).decode()
    abstract = _tex_blocks(doc, parse_html(doc.abstract_html))
    kw = ", ".join(tex_escape(k) for k in doc.keywords)
    body = []
    for s in doc.sections:
        body.append(f"\\section{{{tex_escape(s.title)}}}\n\n{_tex_blocks(doc, parse_html(s.html))}")
    if doc.ai_disclosure:
        body.append("\\section*{Declaration of AI Assistance}\n" + tex_escape(doc.ai_disclosure))
    bibstyle = {"ieee": "IEEEtran", "acm": "ACM-Reference-Format", "springer": "splncs04",
                "elsevier": "elsarticle-num", "apa": "apalike"}[doc.citation_style if t.key == "general" else t.key]
    pre = [f"\\documentclass[{t.latex_options}]{{{t.latex_class}}}", t.extra_preamble]
    if doc.placed and "{graphicx}" not in t.extra_preamble:
        pre.append(r"\usepackage{graphicx}")
    if t.key == "elsevier":
        pre.append("\\begin{document}\n\\begin{frontmatter}")
        pre.append(f"\\title{{{tex_escape(doc.title)}}}\n{_tex_authors(doc)}")
        pre.append(f"\\begin{{abstract}}\n{abstract}\n\\end{{abstract}}")
        pre.append(f"\\begin{{keyword}}\n{kw.replace(', ', ' \\\\sep ')}\n\\end{{keyword}}\n\\end{{frontmatter}}")
    elif t.key == "acm":
        pre.append(f"\\title{{{tex_escape(doc.title)}}}\n{_tex_authors(doc)}")
        pre.append(f"\\begin{{abstract}}\n{abstract}\n\\end{{abstract}}\n\\keywords{{{kw}}}")
        pre.append("\\begin{document}\n\\maketitle")
    else:
        pre.append(f"\\title{{{tex_escape(doc.title)}}}\n{_tex_authors(doc)}")
        pre.append("\\begin{document}\n\\maketitle")
        pre.append(f"\\begin{{abstract}}\n{abstract}\n\\end{{abstract}}")
        if t.key == "ieee":
            pre.append(f"\\begin{{IEEEkeywords}}\n{kw}\n\\end{{IEEEkeywords}}")
        elif t.key == "springer":
            pre.append(f"\\keywords{{{kw.replace(', ', ' \\\\and ')}}}")
        else:
            pre.append(f"\\noindent\\textbf{{Keywords:}} {kw}")
    tex = "\n\n".join(p for p in pre if p) + "\n\n" + "\n\n".join(body)
    tex += f"\n\n\\bibliographystyle{{{bibstyle}}}\n\\bibliography{{references}}\n\n\\end{{document}}\n"
    bib = "\n\n".join(to_bibtex(r) for r in doc.ordered_refs) + "\n"
    return tex, bib


def to_latex_zip(doc: PaperDoc) -> bytes:
    tex, bib = to_latex(doc)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("main.tex", tex)
        z.writestr("references.bib", bib)
        for version, item in doc.placed.items():
            if item.image:
                z.writestr(f"assets/{version}.png", item.image)
        if doc.template.key == "thesis":
            instructions = ("Run lualatex main.tex at least twice, until contents page numbers stabilize.\n"
                            "Check font coverage for your language. Headings, citations and references are "
                            "preformatted to match the saved outline and citation style. Update them manually "
                            "after external edits. references.bib is for interchange, not compilation.\n")
        else:
            instructions = ("Compile: pdflatex main && bibtex main && pdflatex main && pdflatex main\n"
                            "The document class file must be available in your TeX distribution or Overleaf.\n")
        z.writestr("README.txt", f"Template: {doc.template.name}\n{instructions}")
    return buf.getvalue()


def to_bibtex_file(doc: PaperDoc) -> bytes:
    return ("\n\n".join(to_bibtex(r) for r in doc.ordered_refs) + "\n").encode()


# ------------------------------------------------------------------ DOCX

def to_docx(doc: PaperDoc) -> bytes:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    t = doc.template
    front, body, appendices = doc.section_groups()
    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(t.font_size)
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(doc.title)
    r.bold = True
    r.font.size = Pt(t.font_size + 10)
    if doc.authors:
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for i, a in enumerate(doc.authors):
            p.add_run(("; " if i else "") + a.name).bold = True
            if a.affiliation:
                p.add_run(f", {a.affiliation}")
            if a.email and t.key != "thesis":
                p.add_run(f" ({a.email})")
    if t.key == "thesis":
        section = d.sections[0]
        section.left_margin = section.right_margin = Inches(1)
        section.top_margin = section.bottom_margin = Inches(1)
        section.different_first_page_header_footer = True
        st.paragraph_format.line_spacing = 1.5
        d.styles["Heading 1"].paragraph_format.page_break_before = True
        for detail in doc.title_details():
            d.add_paragraph(detail).alignment = WD_ALIGN_PARAGRAPH.CENTER
        page = OxmlElement("w:fldSimple")
        page.set(qn("w:instr"), "PAGE")
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer._p.append(page)

    def add_inlines(par, inl):
        for i in inl:
            if i.xref:
                par.add_run(doc.label(i.xref))
                continue
            if i.cite:
                par.add_run(doc.marker(i.cite))
                continue
            run = par.add_run(i.text)
            run.bold, run.italic = i.bold, i.italic
            if i.code:
                run.font.name = "Courier New"

    def add_visual(version: str):
        item = doc.placed.get(version)
        if not item:
            d.add_paragraph("[Missing figure or table]")
            return
        if item.kind == "figure":
            if item.image:
                par = d.add_paragraph()
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                par.paragraph_format.keep_with_next = True
                width = Inches(2.8 if t.columns == 2 else 5.8)
                picture = par.add_run().add_picture(io.BytesIO(item.image), width=width)
                if picture.height > Inches(6):
                    picture.width = int(picture.width * Inches(6) / picture.height)
                    picture.height = Inches(6)
                picture._inline.docPr.set("descr", item.details.alt)
            else:
                d.add_paragraph("[Missing image]")
        else:
            rows = item.details.rows
            table = d.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            table._tbl.tblPr.append(OxmlElement("w:tblDescription"))
            table._tbl.tblPr[-1].set(qn("w:val"), item.details.alt)
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            for index, (tr, row) in enumerate(zip(table.rows, rows, strict=True)):
                for cell, value in zip(tr.cells, row, strict=True):
                    cell.paragraphs[0].add_run(value).bold = index == 0
        d.add_paragraph(doc.legend(item), style="Caption")

    def add_blocks(blocks, level):
        for b in blocks:
            if b.asset:
                add_visual(b.asset)
            elif b.kind == "h":
                depth = min(9, level + max(1, b.level - 1)) if t.key == "thesis" else min(3, max(2, b.level))
                h = d.add_heading(level=depth)
                add_inlines(h, b.inlines)
            elif b.kind in ("ul", "ol"):
                for it in b.items:
                    add_inlines(d.add_paragraph(style="List Bullet" if b.kind == "ul" else "List Number"), it)
            else:
                par = d.add_paragraph()
                par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                add_inlines(par, b.inlines)

    def add_keywords():
        par = d.add_paragraph()
        par.add_run(f"{t.keywords_label}\u2014" if t.key == "ieee" else f"{t.keywords_label}: ").bold = True
        par.add_run(", ".join(doc.keywords))

    for s in front:
        if s.key == "keywords":
            d.add_page_break()
            add_keywords()
            continue
        d.add_heading(s.title, level=1)
        add_blocks(parse_html(s.html), 1)
        if s.key == "abstract" and doc.keywords:
            add_keywords()
    if doc.abstract_html and t.key != "thesis":
        par = d.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        rr = par.add_run("Abstract\u2014" if t.key == "ieee" else "Abstract. ")
        rr.bold, rr.italic = True, t.key == "ieee"
        for b in parse_html(doc.abstract_html):
            add_inlines(par, b.inlines if b.kind not in ("ul", "ol") else sum(b.items, []))
            par.add_run(" ")
    if doc.keywords and t.key != "thesis":
        add_keywords()
    if t.columns == 2:
        sec = d.add_section(WD_SECTION.CONTINUOUS)
        cols = sec._sectPr.xpath("./w:cols")
        if cols:
            cols[0].set(qn("w:num"), "2")
        else:
            sec._sectPr.append(_cols_el(qn))
    if t.key == "thesis":
        d.add_paragraph("Contents", style="Title").paragraph_format.page_break_before = True
        toc = d.add_paragraph()
        for kind in ("begin", "separate", "end"):
            field = OxmlElement("w:fldChar")
            field.set(qn("w:fldCharType"), kind)
            toc.add_run()._r.append(field)
            if kind == "begin":
                field.set(qn("w:dirty"), "true")
                instruction = OxmlElement("w:instrText")
                instruction.set(qn("xml:space"), "preserve")
                instruction.text = r' TOC \o "1-9" \h \z \u '
                toc.add_run()._r.append(instruction)
            elif kind == "separate":
                toc.add_run("Update this field to display the table of contents.")
        update = OxmlElement("w:updateFields")
        update.set(qn("w:val"), "true")
        d.settings.element.append(update)
    for idx, s in enumerate(body, start=1):
        d.add_heading(s.heading(t, idx), level=min(9, s.level))
        add_blocks(parse_html(s.html), s.level)
    if doc.ai_disclosure:
        d.add_heading("Declaration of AI Assistance", level=1)
        d.add_paragraph(doc.ai_disclosure)
    d.add_heading(doc.references_title, level=1)
    add_blocks(parse_html(doc.references_html), 1)
    for ref in doc.formatted_references():
        par = d.add_paragraph()
        par.paragraph_format.left_indent = Pt(18)
        par.paragraph_format.first_line_indent = Pt(-18)
        for k, piece in enumerate(ref.split("*")):
            run = par.add_run(piece)
            run.italic = k % 2 == 1
            run.font.size = Pt(max(8, t.font_size - 2))
    for s in appendices:
        d.add_heading(s.title, level=1)
        add_blocks(parse_html(s.html), 1)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _cols_el(qn):
    from docx.oxml import OxmlElement

    el = OxmlElement("w:cols")
    el.set(qn("w:num"), "2")
    el.set(qn("w:space"), "360")
    return el


# ------------------------------------------------------------------ PDF

def to_pdf(doc: PaperDoc) -> bytes:
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A4, LETTER
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        FrameBreak,
        Image,
        KeepTogether,
        ListFlowable,
        ListItem,
        NextPageTemplate,
        PageBreak,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )

    t = doc.template
    thesis = t.key == "thesis"
    pagesize = LETTER if t.key in ("ieee", "acm", "apa") else A4
    W, H = pagesize
    margin = 0.75 * inch
    fs = t.font_size
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["Normal"], fontName="Times-Roman", fontSize=fs, leading=fs * 1.25,
                          alignment=TA_JUSTIFY, spaceAfter=fs * 0.5)
    title = ParagraphStyle("title", parent=body, fontName="Times-Bold", fontSize=fs + 10, leading=(fs + 10) * 1.2,
                           alignment=TA_CENTER, spaceAfter=10)
    auth = ParagraphStyle("auth", parent=body, alignment=TA_CENTER, fontSize=fs + 1)
    h1 = ParagraphStyle("h1", parent=body, fontName="Times-Bold", fontSize=fs + 1,
                        alignment=TA_CENTER if t.key == "ieee" else 0, spaceBefore=fs, spaceAfter=fs * 0.4)
    h2 = ParagraphStyle("h2", parent=body, fontName="Times-Italic", fontSize=fs, spaceBefore=fs * 0.6)
    refst = ParagraphStyle("ref", parent=body, fontSize=fs - 1.5, leading=(fs - 1.5) * 1.2, leftIndent=14,
                           firstLineIndent=-14, alignment=0)

    def inline_xml(inl: list[Inline]) -> str:
        out = []
        for i in inl:
            if i.xref:
                out.append(xml_escape(doc.label(i.xref)))
                continue
            if i.cite:
                out.append(xml_escape(doc.marker(i.cite)))
                continue
            s = xml_escape(i.text)
            if i.code:
                s = f'<font face="Courier">{s}</font>'
            if i.bold:
                s = f"<b>{s}</b>"
            if i.italic:
                s = f"<i>{s}</i>"
            out.append(s)
        return "".join(out)

    def visual_flow(version: str):
        item = doc.placed.get(version)
        if not item:
            return [Paragraph("[Missing figure or table]", body)]
        caption = Paragraph(xml_escape(doc.legend(item)), body)
        width = (W - 2 * margin - (t.columns - 1) * 0.25 * inch) / t.columns - 14
        if item.kind == "figure":
            if not item.image:
                return [Paragraph("[Missing image]", body), caption]
            picture = Image(io.BytesIO(item.image), width=width, height=H * 0.58, kind="proportional")
            return [KeepTogether([picture, caption])]
        cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=11, alignment=0)
        rows = [[Paragraph(xml_escape(value), cell) for value in row] for row in item.details.rows]
        table = Table(rows, colWidths=[width / len(rows[0])] * len(rows[0]), repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "#777777"),
                                   ("BACKGROUND", (0, 0), (-1, 0), "#eeeeee"),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return [table, caption]

    def flow(blocks: list[Block]):
        f = []
        for b in blocks:
            if b.asset:
                f.extend(visual_flow(b.asset))
            elif b.kind == "h":
                f.append(Paragraph(inline_xml(b.inlines), h2))
            elif b.kind in ("ul", "ol"):
                f.append(ListFlowable([ListItem(Paragraph(inline_xml(it), body)) for it in b.items],
                                      bulletType="bullet" if b.kind == "ul" else "1", leftIndent=12))
            else:
                f.append(Paragraph(inline_xml(b.inlines), body))
        return f

    class ThesisPDF(BaseDocTemplate):
        def afterFlowable(self, flowable):
            if hasattr(flowable, "toc_level"):
                self.notify("TOCEntry", (flowable.toc_level, flowable.text, self.page))

    def heading(label: str, level: int = 1):
        if thesis and level == 1:
            story.append(PageBreak())
        paragraph = Paragraph(xml_escape(label), h1 if level == 1 else h2)
        if thesis:
            paragraph.toc_level = level - 1
            paragraph.keepWithNext = True
        story.append(paragraph)

    story = [Paragraph(xml_escape(doc.title), title)]
    if doc.authors:
        story.append(Paragraph("<br/>".join(
            xml_escape(a.name + (f", {a.affiliation}" if a.affiliation else "")
                       + (f" ({a.email})" if a.email and not thesis else ""))
            for a in doc.authors), auth))
    story.append(Spacer(1, 10))
    if t.columns == 2:
        story.append(NextPageTemplate("two"))
        story.append(FrameBreak())
    front, sections, appendices = doc.section_groups()
    if thesis:
        from reportlab.platypus.tableofcontents import TableOfContents

        story.extend(Paragraph(xml_escape(detail), auth) for detail in doc.title_details())
        for s in front:
            heading(s.title)
            story.extend(flow(parse_html(s.html)))
            if s.key in ("abstract", "keywords") and doc.keywords:
                prefix = "<b>Keywords:</b> " if s.key == "abstract" else ""
                story.append(Paragraph(prefix + xml_escape(", ".join(doc.keywords)), body))
        toc = TableOfContents()
        toc.levelStyles = [ParagraphStyle(f"toc{i}", parent=body, alignment=0, leftIndent=12 * i,
                                          rightIndent=32, spaceBefore=0) for i in range(9)]
        story.extend([PageBreak(), Paragraph("Contents", h1), toc])
    elif doc.abstract_html:
        abs_xml = " ".join(inline_xml(b.inlines) for b in parse_html(doc.abstract_html) if b.inlines)
        story.append(Paragraph(f"<b><i>Abstract</i></b>\u2014<b>{abs_xml}</b>" if t.key == "ieee"
                               else f"<b>Abstract.</b> {abs_xml}", body))
    if doc.keywords and not thesis:
        story.append(Paragraph(f"<b>{t.keywords_label}:</b> " + xml_escape(", ".join(doc.keywords)), body))
    for idx, s in enumerate(sections, start=1):
        heading(heading_label(t, idx) + s.title.upper() if t.key == "ieee" else s.heading(t, idx), s.level)
        story.extend(flow(parse_html(s.html)))
    if doc.ai_disclosure:
        heading("Declaration of AI Assistance")
        story.append(Paragraph(xml_escape(doc.ai_disclosure), body))
    heading("REFERENCES" if t.key == "ieee" else doc.references_title)
    story.extend(flow(parse_html(doc.references_html)))
    for ref in doc.formatted_references():
        parts = xml_escape(ref).split("*")
        story.append(Paragraph("".join(f"<i>{p}</i>" if k % 2 else p for k, p in enumerate(parts)), refst))
    for s in appendices:
        heading(s.title)
        story.extend(flow(parse_html(s.html)))

    buf = io.BytesIO()
    template = ThesisPDF if thesis else BaseDocTemplate
    d = template(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin, topMargin=margin,
                 bottomMargin=margin, title=doc.title, author=", ".join(a.name for a in doc.authors))
    fw = W - 2 * margin
    if t.columns == 2:
        gap = 0.25 * inch
        cw = (fw - gap) / 2
        header_h = 2.0 * inch
        first = PageTemplate("first", frames=[
            Frame(margin, H - margin - header_h, fw, header_h, id="hdr"),
            Frame(margin, margin, cw, H - 2 * margin - header_h, id="c1"),
            Frame(margin + cw + gap, margin, cw, H - 2 * margin - header_h, id="c2"),
        ])
        two = PageTemplate("two", frames=[Frame(margin, margin, cw, H - 2 * margin, id="l"),
                                          Frame(margin + cw + gap, margin, cw, H - 2 * margin, id="r")])
        d.addPageTemplates([first, two])
    elif thesis:
        def footer(canvas, document):
            if document.page > 1:
                canvas.drawCentredString(W / 2, margin / 2, str(document.page))

        d.addPageTemplates([PageTemplate("thesis", frames=[Frame(margin, margin, fw, H - 2 * margin)],
                                         onPage=footer)])
        d.multiBuild(story)
        return buf.getvalue()
    else:
        d.addPageTemplates([PageTemplate("one", frames=[Frame(margin, margin, fw, H - 2 * margin)])])
    d.build(story)
    return buf.getvalue()


EXPORTERS = {
    "markdown": (to_markdown, "md", "text/markdown"),
    "latex": (to_latex_zip, "zip", "application/zip"),
    "bibtex": (to_bibtex_file, "bib", "application/x-bibtex"),
    "docx": (to_docx, "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": (to_pdf, "pdf", "application/pdf"),
}
