import io
import zipfile

import pytest
from docx import Document

from app.schemas.assessment import AssessmentIn, RubricIn
from app.services.assessment.indicators import ExperimentalIndicator, extract_features
from app.services.assessment.quality import DEFAULT_RUBRIC, assess_quality
from app.services.assessment.segments import eligible_segments, segment_pages
from app.services.assessment.similarity import compare
from app.services.documents import DOCX_TYPE, InvalidDocument, PageText, extract_pages, validate_upload

PROSE = (
    "We compared the observations from two openly described synthetic experiments. "
    "The smaller sample limits generalization, and the observed pattern needs replication. "
    "Each condition used identical parameters to isolate the effect under study. "
)


def test_local_overlap_is_a_union_with_exact_page_and_unicode_locations():
    text = "😀 One two three four five six seven eight nine ten eleven twelve."
    _, segments, _ = segment_pages([PageText(1, text)])
    a = [PageText(2, "ONE, two three four five six seven eight nine.")]
    b = [PageText(3, "five six seven eight nine ten eleven twelve")]
    report = compare(text, segments, [({"id": "a"}, a), ({"id": "b"}, b)])
    assert report["eligible_words"] == report["matched_words"] == 12
    assert report["percent"] == 100
    assert [s["matched_words"] for s in report["sources"]] == [9, 8]
    match = report["sources"][1]["matches"][0]
    assert match["source_page"] == 3 and text[match["start"]:match["end"]] == b[0].text
    split = [PageText(1, "one two three four"), PageText(2, "five six seven eight")]
    assert compare(text, segments, [({}, split)])["percent"] is None
    assert compare(text, [], [({}, a)])["percent"] is None
    assert compare(text, segments, [])["percent"] is None
    assert compare(text, segments, [({}, [PageText(1, "other " * 10)])])["percent"] == 0


def test_custom_bibliography_does_not_swallow_the_next_manuscript_section():
    pages = [PageText(1, "## Works cited\n\n" + PROSE), PageText(2, "## Supporting material\n\n" + PROSE)]
    _, segments, _ = segment_pages(pages, manuscript_roles={1: "references", 2: "thesis_appendices"})
    assert [s["kind"] for s in segments] == ["heading", "reference", "heading", "prose"]


def test_locations_and_exclusions():
    pages = [
        PageText(
            1,
            "Introduction\n\n" + PROSE + "\n\n> quoted source\n\nx = y + z\n\n| A | B |\n\n"
            '```python\nprint("hello")\n```\n\nReferences\n\n[1] Example reference.',
        ),
        PageText(2, "Conclusion\n\n" + PROSE),
    ]
    text, segments, _ = segment_pages(pages)
    assert {s["kind"] for s in segments} >= {
        "prose",
        "heading",
        "quotation",
        "equation",
        "table_or_caption",
        "code",
        "reference",
    }
    selected = eligible_segments(segments, [])
    assert len(selected) == 2 and selected[1]["page"] == 2
    for s in selected:
        assert text[s["start"] : s["end"]] == PROSE.strip()
        for sentence in s["sentences"]:
            assert text[sentence["start"] : sentence["end"]].strip()
            assert s["start"] <= sentence["start"] < sentence["end"] <= s["end"]
    assert eligible_segments(segments, [s["id"] for s in selected]) == []


def test_indicator_never_fabricates_probability():
    text, segments, _ = segment_pages([PageText(1, "\n\n".join([PROSE * 3] * 3))])
    result = ExperimentalIndicator().assess(text, segments, language="en", domain="medicine", document_type="paper")
    assert result["status"] == "experimental"
    assert result["probability"] is None and result["confidence"] is None
    assert result["model"]["evaluation_dataset"] is None
    assert result["out_of_distribution"] == "not_validated"
    assert result["segments"] and result["segments"][0]["sentence_lengths"]
    for language, selected, status in [("te", segments, "unsupported_language"), ("en", [], "insufficient_text")]:
        assert (
            ExperimentalIndicator().assess(text, selected, language=language, domain="", document_type="paper")[
                "status"
            ]
            == status
        )
    assert extract_features(PROSE) == extract_features(PROSE)


def test_rubric_not_assessed_and_determinism():
    text, segments, _ = segment_pages([PageText(1, PROSE * 4)])
    config = AssessmentIn(extraction_confirmed=True).model_dump()
    report = assess_quality(text, segments, {}, config, DEFAULT_RUBRIC)
    assert report == assess_quality(text, segments, {}, config, DEFAULT_RUBRIC)
    assert report["overall_score"] is None
    for key in ("methodology", "citations", "evidence", "submission", "structure"):
        d = next(d for d in report["dimensions"] if d["key"] == key)
        assert d["status"] == "not_assessed" and d["score"] is None
    config.update(required_sections=["Introduction"], max_words=40)
    report = assess_quality(text, segments, {"headings": ["Introduction"]}, config, DEFAULT_RUBRIC)
    assert report["assessed_dimensions"] == 4 and report["overall_score"] is not None
    assert report["rubric"]["formula"]
    assert any(f["category"] == "submission" for f in report["findings"])


def test_citation_metadata_is_not_claim_evidence():
    text, segments, _ = segment_pages([PageText(1, PROSE * 4 + " These findings prove superiority [@missing].")])
    context = {
        "references": [{"cite_key": "known", "doi": "10.1234/test", "verification_status": "mismatch"}],
        "claims": [{"claim_text": "Old version claim", "source_passage": "Passage", "locator": "p1"}],
    }
    result = assess_quality(
        text, segments, context, AssessmentIn(extraction_confirmed=True).model_dump(), DEFAULT_RUBRIC
    )
    assert result["references"][0]["claim_support"] == "not_verified_by_this_assessment"
    assert result["evidence_records"] == []
    assert any(f["evidence"] == "missing" for f in result["findings"])
    assert next(d for d in result["dimensions"] if d["key"] == "citations")["score"] < 100


def test_docx_bounded_extraction():
    doc = Document()
    doc.add_heading("Introduction", 1)
    doc.add_paragraph(PROSE)
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "label"
    table.cell(0, 1).text = "value"
    buffer = io.BytesIO()
    doc.save(buffer)
    data = buffer.getvalue()
    assert validate_upload("paper.docx", DOCX_TYPE, data, 20) == DOCX_TYPE
    pages = extract_pages(data, DOCX_TYPE)
    assert PROSE in pages[0].text and "| label | value |" in pages[0].text
    with pytest.raises(InvalidDocument):
        validate_upload("bad.docx", DOCX_TYPE, b"not docx", 20)
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("word/vbaProject.bin", b"macro")
    with pytest.raises(InvalidDocument):
        validate_upload("macro.docx", DOCX_TYPE, bad.getvalue(), 20)


def test_rubric_requires_coverage_and_finite_weights():
    with pytest.raises(ValueError):
        RubricIn(version="bad", weights={**DEFAULT_RUBRIC["weights"], "language": float("nan")})
    with pytest.raises(ValueError):
        RubricIn(version="bad", weights=DEFAULT_RUBRIC["weights"], minimum_dimensions=1)
