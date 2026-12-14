"""Paper exporters: Markdown, LaTeX (+BibTeX, zipped), DOCX, PDF, BibTeX."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape as xml_escape

from app.services.citations.formatting import format_reference, in_text_marker, to_bibtex
from app.services.export.html_blocks import Block, Inline, cite_keys_in_order, parse_html
from app.services.export.templates import Template, get_template, heading_label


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

    def __post_init__(self):
        self.template: Template = get_template(self.template_key)
        order: list[str] = []
        for html in [self.abstract_html] + [s.html for s in self.sections]:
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
            parts = [in_text_marker("apa", 0, by_key[k]).strip("()") for k, n in refs if n]
            return f"({'; '.join(parts)})" if parts else "[?]"
        nums = sorted(n for _, n in refs if n)
        return "[" + ", ".join(str(n) for n in nums) + "]" if nums else "[?]"

    def formatted_references(self) -> list[str]:
        numbered = self.citation_style != "apa"
        return [format_reference(r, self.citation_style, i + 1 if numbered else None)
                for i, r in enumerate(self.ordered_refs)]


# ------------------------------------------------------------------ Markdown

def _md_inline(doc: PaperDoc, inl: list[Inline]) -> str:
    out = []
    for i in inl:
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


def _md_blocks(doc: PaperDoc, blocks: list[Block], base_level: int) -> list[str]:
    out = []
    for b in blocks:
        if b.kind == "h":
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
    if doc.authors:
        lines.append(", ".join(a.name + (f" ({a.affiliation})" if a.affiliation else "") for a in doc.authors))
        lines.append("")
    if doc.abstract_html:
        lines += ["**Abstract** \u2014 " + " ".join(_md_blocks(doc, parse_html(doc.abstract_html), 3)), ""]
    if doc.keywords:
        lines += [f"**{doc.template.keywords_label}:** " + ", ".join(doc.keywords), ""]
    for idx, s in enumerate(doc.sections, start=1):
        lines += [f"## {heading_label(doc.template, idx)}{s.title}", ""]
        lines += [p + "\n" for p in _md_blocks(doc, parse_html(s.html), 3)]
    if doc.ai_disclosure:
        lines += ["## Declaration of AI Assistance", "", doc.ai_disclosure, ""]
    lines += ["## References", ""] + [r + "\n" for r in doc.formatted_references()]
    return "\n".join(lines).encode()


# ------------------------------------------------------------------ LaTeX

_TEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
        "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex_escape(s: str) -> str:
    return "".join(_TEX.get(c, c) for c in s)


def _tex_inline(doc: PaperDoc, inl: list[Inline]) -> str:
    out = []
    for i in inl:
        if i.cite:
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


def _tex_blocks(doc: PaperDoc, blocks: list[Block]) -> str:
    out = []
    for b in blocks:
        if b.kind == "h":
            cmd = "subsection" if b.level <= 3 else "subsubsection"
            out.append(f"\\{cmd}{{{_tex_inline(doc, b.inlines)}}}")
        elif b.kind in ("ul", "ol"):
            env = "itemize" if b.kind == "ul" else "enumerate"
            items = "\n".join(f"  \\item {_tex_inline(doc, it)}" for it in b.items)
            out.append(f"\\begin{{{env}}}\n{items}\n\\end{{{env}}}")
        elif b.kind == "quote":
            out.append(f"\\begin{{quote}}{_tex_inline(doc, b.inlines)}\\end{{quote}}")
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


def to_latex(doc: PaperDoc) -> tuple[str, str]:
    t = doc.template
    abstract = _tex_blocks(doc, parse_html(doc.abstract_html))
    kw = ", ".join(tex_escape(k) for k in doc.keywords)
    body = []
    for s in doc.sections:
        body.append(f"\\section{{{tex_escape(s.title)}}}\n\n{_tex_blocks(doc, parse_html(s.html))}")
    if doc.ai_disclosure:
        body.append("\\section*{Declaration of AI Assistance}\n" + tex_escape(doc.ai_disclosure))
    bibstyle = {"ieee": "IEEEtran", "acm": "ACM-Reference-Format", "springer": "splncs04",
                "elsevier": "elsarticle-num", "apa": "apalike"}[t.key]
    pre = [f"\\documentclass[{t.latex_options}]{{{t.latex_class}}}", t.extra_preamble]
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
        z.writestr("README.txt", f"Template: {doc.template.name}\nCompile: pdflatex main && bibtex main && "
                                 "pdflatex main && pdflatex main\nThe document class file must be available "
                                 "in your TeX distribution or Overleaf.\n")
    return buf.getvalue()


def to_bibtex_file(doc: PaperDoc) -> bytes:
    return ("\n\n".join(to_bibtex(r) for r in doc.ordered_refs) + "\n").encode()


# ------------------------------------------------------------------ DOCX

def to_docx(doc: PaperDoc) -> bytes:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    t = doc.template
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
            if a.email:
                p.add_run(f" ({a.email})")

    def add_inlines(par, inl):
        for i in inl:
            if i.cite:
                par.add_run(doc.marker(i.cite))
                continue
            run = par.add_run(i.text)
            run.bold, run.italic = i.bold, i.italic
            if i.code:
                run.font.name = "Courier New"

    def add_blocks(blocks):
        for b in blocks:
            if b.kind == "h":
                h = d.add_heading(level=min(3, max(2, b.level)))
                add_inlines(h, b.inlines)
            elif b.kind in ("ul", "ol"):
                for it in b.items:
                    add_inlines(d.add_paragraph(style="List Bullet" if b.kind == "ul" else "List Number"), it)
            else:
                par = d.add_paragraph()
                par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                add_inlines(par, b.inlines)

    if doc.abstract_html:
        par = d.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        rr = par.add_run("Abstract\u2014" if t.key == "ieee" else "Abstract. ")
        rr.bold, rr.italic = True, t.key == "ieee"
        for b in parse_html(doc.abstract_html):
            add_inlines(par, b.inlines if b.kind not in ("ul", "ol") else sum(b.items, []))
            par.add_run(" ")
    if doc.keywords:
        par = d.add_paragraph()
        par.add_run(f"{t.keywords_label}\u2014" if t.key == "ieee" else f"{t.keywords_label}: ").bold = True
        par.add_run(", ".join(doc.keywords))
    if t.columns == 2:
        sec = d.add_section(WD_SECTION.CONTINUOUS)
        cols = sec._sectPr.xpath("./w:cols")
        if cols:
            cols[0].set(qn("w:num"), "2")
        else:
            sec._sectPr.append(_cols_el(qn))
    for idx, s in enumerate(doc.sections, start=1):
        d.add_heading(f"{heading_label(t, idx)}{s.title}", level=1)
        add_blocks(parse_html(s.html))
    if doc.ai_disclosure:
        d.add_heading("Declaration of AI Assistance", level=1)
        d.add_paragraph(doc.ai_disclosure)
    d.add_heading("References", level=1)
    for ref in doc.formatted_references():
        par = d.add_paragraph()
        par.paragraph_format.left_indent = Pt(18)
        par.paragraph_format.first_line_indent = Pt(-18)
        for k, piece in enumerate(ref.split("*")):
            run = par.add_run(piece)
            run.italic = k % 2 == 1
            run.font.size = Pt(max(8, t.font_size - 2))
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
        ListFlowable,
        ListItem,
        NextPageTemplate,
        PageTemplate,
        Paragraph,
        Spacer,
    )

    t = doc.template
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

    def flow(blocks: list[Block]):
        f = []
        for b in blocks:
            if b.kind == "h":
                f.append(Paragraph(inline_xml(b.inlines), h2))
            elif b.kind in ("ul", "ol"):
                f.append(ListFlowable([ListItem(Paragraph(inline_xml(it), body)) for it in b.items],
                                      bulletType="bullet" if b.kind == "ul" else "1", leftIndent=12))
            else:
                f.append(Paragraph(inline_xml(b.inlines), body))
        return f

    story = [Paragraph(xml_escape(doc.title), title)]
    if doc.authors:
        story.append(Paragraph("<br/>".join(
            xml_escape(a.name + (f", {a.affiliation}" if a.affiliation else "") + (f" ({a.email})" if a.email else ""))
            for a in doc.authors), auth))
    story.append(Spacer(1, 10))
    if t.columns == 2:
        story.append(NextPageTemplate("two"))
        story.append(FrameBreak())
    if doc.abstract_html:
        abs_xml = " ".join(inline_xml(b.inlines) for b in parse_html(doc.abstract_html) if b.inlines)
        story.append(Paragraph(f"<b><i>Abstract</i></b>\u2014<b>{abs_xml}</b>" if t.key == "ieee"
                               else f"<b>Abstract.</b> {abs_xml}", body))
    if doc.keywords:
        story.append(Paragraph(f"<b>{t.keywords_label}:</b> " + xml_escape(", ".join(doc.keywords)), body))
    for idx, s in enumerate(doc.sections, start=1):
        label = heading_label(t, idx)
        story.append(Paragraph(xml_escape(f"{label}{s.title.upper() if t.key == 'ieee' else s.title}"), h1))
        story.extend(flow(parse_html(s.html)))
    if doc.ai_disclosure:
        story.append(Paragraph("Declaration of AI Assistance", h1))
        story.append(Paragraph(xml_escape(doc.ai_disclosure), body))
    story.append(Paragraph("REFERENCES" if t.key == "ieee" else "References", h1))
    for ref in doc.formatted_references():
        parts = xml_escape(ref).split("*")
        story.append(Paragraph("".join(f"<i>{p}</i>" if k % 2 else p for k, p in enumerate(parts)), refst))

    buf = io.BytesIO()
    d = BaseDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin, topMargin=margin,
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
