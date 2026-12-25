import io
import zipfile

from docx import Document
from pypdf import PdfReader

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


def test_thesis_docx_keeps_all_100000_body_words_and_title_details():
    doc = make_doc("thesis")
    doc.thesis_profile = {"degree": "PhD", "supervisors": "A. Example"}
    doc.sections = [SectionDoc(f"chapter{i}", f"Chapter {i}", "<p>" + "evidence " * 10_000 + "</p>")
                    for i in range(10)]
    output = Document(io.BytesIO(to_docx(doc)))
    text = "\n".join(p.text for p in output.paragraphs)
    assert text.count("evidence ") == 100_000
    assert text.index("PhD") < text.index("Contents") < text.index("Chapter 0") < text.index("Chapter 9")
    assert "Supervisors: A. Example" in text and "ada@example.org" not in text
    assert "TOC " in output.element.xml


def test_thesis_renderers_share_front_matter_citations_and_appendices():
    doc = PaperDoc(
        title="An archive study", authors=[], abstract_title="Summary", abstract_html="<p>Research scope.</p>",
        keywords=["History"], template_key="thesis", citation_style="ieee",
        sections=[
            SectionDoc("thesis_acknowledgements", "Thanks", "<p>With gratitude.</p>"),
            SectionDoc("thesis_rights", "Permissions", "<p>Rights statement.</p>"),
            SectionDoc("thesis_figures", "Figures", "<p>Map of sites</p>"),
            SectionDoc("introduction", "Introduction", "<p>Text</p>", "1"),
            SectionDoc("records", "Records", "<p>Survey results.</p>", "1.1"),
            SectionDoc("thesis_appendices", "Appendix A", '<p>Notes <span data-cite="notes">[1]</span></p>'),
        ],
        references_title="Bibliography", references_html='<p>Catalogue <span data-cite="cat">[2]</span></p>',
        references=[Ref(cite_key="notes", title="Archive notes"), Ref(cite_key="cat", title="Archive index")],
    )
    output = Document(io.BytesIO(to_docx(doc)))
    assert output.sections[0].different_first_page_header_footer
    assert "PAGE" in output.sections[0].footer._element.xml
    pages = [p.extract_text() for p in PdfReader(io.BytesIO(to_pdf(doc))).pages]
    contents = next(page for page in pages if "Contents" in page)
    assert "1.1 Records" in contents and "Appendix A" in contents
    assert pages[-1].startswith(f"{len(pages)}\nAppendix A")
    pdf = "\n".join("Contents" if page == contents else page for page in pages)
    tex = zipfile.ZipFile(io.BytesIO(to_latex_zip(doc))).read("main.tex").decode()
    assert r"\section*{1.1 Records}\addcontentsline{toc}{section}{1.1 Records}" in tex
    for text in (to_markdown(doc).decode(), "\n".join(p.text for p in output.paragraphs),
                 pdf, tex.replace(r"\tableofcontents", "Contents")):
        labels = ["Permissions", "Summary", "Research scope.", "Keywords", "Thanks", "Contents",
                  "Figures", "Map of sites", "1 Introduction", "1.1 Records", "Bibliography", "Catalogue [1]",
                  "Archive index", "Archive notes", "Appendix A", "Notes [2]"]
        offsets = [text.index(label) for label in labels]
        assert offsets == sorted(offsets)
        assert text.count("Keywords") == text.count("Research scope.") == 1
    assert doc.marker(["cat", "missing"]) == "[1, ?]"


def test_markdown():
    md = to_markdown(make_doc()).decode()
    assert "# Measuring Citation Faithfulness" in md and "[1]" in md and "References" in md


def test_general_manuscript_latex_uses_selected_style():
    bundle = zipfile.ZipFile(io.BytesIO(to_latex_zip(make_doc("general", "apa"))))
    assert b"\\bibliographystyle{apalike}" in bundle.read("main.tex")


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
