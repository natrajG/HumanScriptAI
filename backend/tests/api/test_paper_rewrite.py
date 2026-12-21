from io import BytesIO

import pdfplumber
from docx import Document
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table

from app.services.documents import PageText
from app.services.paper_rewrite import chunk_paragraphs, parse_paper
from app.services.rewrite_pdf import extract_layout
from tests.conftest import register

PAPER = """A Transparent Framework for Process Selection
in Additive Manufacturing
Jane Doe
Independent Researcher
jane@example.org
Abstract—Selecting a process is hard. This paper proposes a very simple ranked
approach with 6 criteria.
Index Terms—additive manufacturing, decision support
I. Introduction
Additive manufacturing is a family of technologies [1], [2]. Each has very
different limits and costs across 5 alloys.
A. Scope
We study scoring only.
II. Conclusion
The method is very transparent.
References
[1] A. Author, "One," J. X, 2020.
[2] B. Author, "Two," J. Y, 2021.
"""


def test_parse_paper_sections():
    paper = parse_paper([PageText(1, PAPER)])
    assert paper.title == "A Transparent Framework for Process Selection in Additive Manufacturing"
    assert paper.author_lines[0] == "Jane Doe"
    assert paper.keywords.startswith("additive manufacturing")
    heads = [s.heading for s in paper.sections]
    assert heads == ["Abstract", "I. Introduction", "II. Conclusion", "References"]
    refs = paper.sections[-1]
    assert refs.verbatim and len(refs.paragraphs) == 2
    assert any(p.startswith("### A. Scope") for p in paper.sections[1].paragraphs)


def test_chunking_keeps_headings_with_text():
    paras = ["### A. Head"] + ["word " * 200] * 3
    chunks = chunk_paragraphs(paras, max_words=300)
    assert chunks[0][0] == "### A. Head" and len(chunks[0]) >= 2


def test_plain_pdf_keeps_existing_parser():
    buf = BytesIO()
    canvas = Canvas(buf)
    canvas.drawString(60, 700, "Plain document without tables or figures.")
    canvas.save()
    assert extract_layout(buf.getvalue()) == []


async def test_pdf_layout_survives_rewrite_and_edits(client):
    buf = BytesIO()
    canvas = Canvas(buf)
    canvas.drawString(60, 750, "Privacy Guide")
    canvas.drawString(60, 738, "Jane Doe")
    canvas.drawString(60, 726, "Introduction")
    canvas.drawString(60, 710, "These are very important privacy rules.")
    original = "Keep very sensitive information in a safe place."
    table = Table([["Area", "Advice"], ["Security", original], ["Days", "30"]],
                  colWidths=[100, 320], style=[("GRID", (0, 0), (-1, -1), 1, "black")])
    table.wrapOn(canvas, 420, 200)
    table.drawOn(canvas, 60, 600)
    canvas.rect(60, 500, 100, 50)
    canvas.drawString(70, 520, "Diagram label")
    canvas.line(160, 525, 210, 525)
    canvas.rect(210, 500, 100, 50)
    canvas.drawString(60, 460, "References")
    canvas.drawString(60, 430, "[1] A very important reference.")
    canvas.save()

    headers = await register(client)
    files = {"file": ("privacy.pdf", buf.getvalue(), "application/pdf")}
    created = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers)
    assert created.status_code == 201 and "layout" not in created.json()
    url = "/api/v1/rewrite/jobs/" + created.json()["id"]
    job = (await client.get(url, headers=headers)).json()
    assert job["status"] == "done"
    assert job["title"] == "Privacy Guide" and job["author_lines"] == ["Jane Doe"]
    intro, cell, refs = job["sections"]
    assert "very" not in intro["rewritten"] and cell["original"] == original
    assert "very" not in cell["rewritten"] and refs["verbatim"]
    edited = "Only allow access to authorized staff."
    edit = await client.patch(url + "/sections/1", headers=headers, json={"rewritten": edited})
    assert edit.status_code == 200

    async def download(fmt, version="rewritten"):
        response = await client.get(url + "/download", headers=headers, params={"format": fmt, "version": version})
        assert response.status_code == 200
        return BytesIO(response.content)

    assert Document(await download("docx", "original")).tables[0].cell(1, 1).text == original
    doc = Document(await download("docx"))
    assert len(doc.inline_shapes) == 1 and doc.tables[0].cell(1, 1).text == edited
    with pdfplumber.open(await download("pdf")) as pdf:
        page = pdf.pages[0]
        assert page.extract_table() == [["Area", "Advice"], ["Security", edited], ["Days", "30"]]
        assert len(page.images) == 1 and page.find_tables()[0].bbox[3] < page.images[0]["top"]
        assert "Diagram label" not in page.extract_text() and "[1] A very important reference." in page.extract_text()
    assert f"Security\t{edited}\nDays\t30" in (await download("txt")).getvalue().decode()


async def test_rewrite_job_end_to_end(client):
    h = await register(client)
    files = {"file": ("paper.txt", PAPER.encode(), "text/plain")}
    r = await client.post("/api/v1/rewrite/jobs", files=files, data={"mode": "full"}, headers=h)
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    job = (await client.get(f"/api/v1/rewrite/jobs/{job_id}", headers=h)).json()
    assert job["status"] == "done", job
    assert job["progress"]["done"] == job["progress"]["total"] > 0
    intro = job["sections"][1]
    assert "[1], [2]" in intro["rewritten"] and "very" not in intro["rewritten"]
    assert job["sections"][-1]["rewritten"].startswith("[1]")
    assert job["quality"]["sections_checked"] == sum(not s["verbatim"] for s in job["sections"])
    assert job["quality"]["score"] == 84 and job["quality"]["models"]
    assert intro["quality"]["passed"] and intro["quality"]["scores"]["citation_integrity"] == 100
    assert "quality" not in job["sections"][-1]
    e = await client.patch(f"/api/v1/rewrite/jobs/{job_id}/sections/1", json={"rewritten": "Edited text [1]."},
                           headers=h)
    assert e.json()["sections"][1]["quality"] == {"status": "stale"}
    v = await client.post(f"/api/v1/rewrite/jobs/{job_id}/sections/1/validate", headers=h)
    assert v.status_code == 200 and v.json()["sections"][1]["quality"]["status"] == "ok"
    assert (await client.post(f"/api/v1/rewrite/jobs/{job_id}/sections/{len(job['sections']) - 1}/validate",
                              headers=h)).status_code == 404
    for fmt in ("docx", "pdf", "txt"):
        d = await client.get(f"/api/v1/rewrite/jobs/{job_id}/download?format={fmt}", headers=h)
        assert d.status_code == 200 and len(d.content) > 100
    txt = (await client.get(f"/api/v1/rewrite/jobs/{job_id}/download?format=txt", headers=h)).text
    assert "I. Introduction" in txt and "very" not in txt.split("References")[0]
    other = await register(client, email="other@example.org")
    assert (await client.get(f"/api/v1/rewrite/jobs/{job_id}", headers=other)).status_code == 404


async def test_recheck_improves_section_using_prior_feedback(client, fake_llm):
    h = await register(client, email="recheck@example.org")
    files = {"file": ("paper.txt", PAPER.encode(), "text/plain")}
    r = await client.post("/api/v1/rewrite/jobs", files=files, data={"mode": "full"}, headers=h)
    job_id = r.json()["id"]
    job = (await client.get(f"/api/v1/rewrite/jobs/{job_id}", headers=h)).json()
    # The section already has an "ok" quality review with issues/suggestions from the initial run_rewrite pass.
    assert job["sections"][1]["quality"]["status"] == "ok"
    before_calls = len(fake_llm.calls)
    v = await client.post(f"/api/v1/rewrite/jobs/{job_id}/sections/1/validate", headers=h)
    assert v.status_code == 200
    section = v.json()["sections"][1]
    assert section["quality"]["status"] == "ok"
    # Re-check must do an extra improvement pass (addressing the prior review's issues/suggestions) before
    # re-scoring, not just re-run the same review on unchanged text: a plain re-score alone is 1 reviewer call.
    assert len(fake_llm.calls) - before_calls > 1
    assert any(c.task == "paper_rewrite" for c in fake_llm.calls[before_calls:])
