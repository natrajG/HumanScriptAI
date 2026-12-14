import io
import zipfile

from docx import Document

from app.services.export.exporters import (
    AuthorInfo,
    PaperDoc,
    SectionDoc,
    to_bibtex_file,
    to_docx,
    to_latex_zip,
    to_markdown,
    to_pdf,
)
from tests.unit.test_citations import Ref


def make_doc(template="ieee", style="ieee"):
    return PaperDoc(
        title="Measuring Citation Faithfulness",
        authors=[AuthorInfo("Ada Lovelace", "Test University", "ada@example.org")],
        abstract_html="<p>We study citation faithfulness.</p>",
        keywords=["RAG", "faithfulness"],
        sections=[SectionDoc("introduction", "Introduction",
                             '<p>RAG grounds outputs <span data-cite="lovelace2023retrieval" class="citation">'
                             '[1]</span> &amp; uses 50% less memory.</p><ul><li>Item</li></ul>')],
        references=[Ref()], template_key=template, citation_style=style,
        ai_disclosure="Portions were drafted with AI assistance and reviewed by the authors.",
    )


def test_markdown():
    md = to_markdown(make_doc()).decode()
    assert "# Measuring Citation Faithfulness" in md and "[1]" in md and "References" in md


def test_latex_escapes_and_cites():
    z = zipfile.ZipFile(io.BytesIO(to_latex_zip(make_doc())))
    names = z.namelist()
    tex = z.read(next(n for n in names if n.endswith(".tex"))).decode()
    assert "\\cite{lovelace2023retrieval}" in tex
    assert "50\\%" in tex and "\\&" in tex
    assert any(n.endswith(".bib") for n in names)


def test_docx_contains_sections():
    d = Document(io.BytesIO(to_docx(make_doc())))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Introduction" in text and "Measuring Citation Faithfulness" in text and "[1]" in text


def test_pdf_is_valid():
    data = to_pdf(make_doc("acm", "apa"))
    assert data.startswith(b"%PDF") and len(data) > 1000


def test_bibtex_file_and_warnings():
    doc = make_doc()
    assert b"@inproceedings{lovelace2023retrieval" in to_bibtex_file(doc)
    doc2 = PaperDoc(title="t", authors=[], abstract_html="", keywords=[],
                    sections=[SectionDoc("x", "X", '<p><span data-cite="ghost" class="citation">?</span></p>')],
                    references=[], template_key="ieee", citation_style="ieee")
    assert any("ghost" in w for w in doc2.warnings)
