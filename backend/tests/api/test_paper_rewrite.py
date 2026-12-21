from io import BytesIO
from types import SimpleNamespace

import pdfplumber
import pytest
from docx import Document
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table

from app.services.documents import PageText
from app.services.paper_rewrite import chunk_paragraphs, parse_layout, parse_paper, rewrite_chunk
from app.services.rewrite_pdf import extract_layout
from tests import conftest
from tests.conftest import register


@pytest.fixture(autouse=True)
def rewrite_provider(fake_llm, monkeypatch):
    from app.services.llm.router import get_router

    monkeypatch.setattr(fake_llm, "name", "openai")
    monkeypatch.setattr(fake_llm, "is_local", False)
    monkeypatch.setattr(get_router(), "providers", {"openai": fake_llm})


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


def test_suggested_answer_heading_stays_outside_editable_prose():
    heading = "Suggested answer (edit to match your actual project)"
    paper = parse_layout([{"kind": "line", "text": value, "gap": True}
                          for value in ["Privacy Guide", heading, "We will ask for consent where required."]])
    assert paper.layout[1] == {"kind": "h1", "text": heading}
    assert paper.sections[0].heading == heading and heading not in paper.sections[0].paragraphs


@pytest.mark.parametrize(("source", "bad"), [
    ("We will follow the rules.", "Adherence to the rules will be ensured."),
    ("GDPR may apply.", "GDPR applies."),
    ("Do not share data unless authorized.", "Share data with all authorized users."),
    ("Keep data for 30 days [1].", "Keep data for 90 days [1]."),
    ("Keep data for 30 days [1].", "Keep data for 30 days."),
])
async def test_rewrite_rejects_voice_or_meaning_loss(source, bad):
    calls = []

    async def complete(req):
        calls.append(req)
        return SimpleNamespace(text=bad, provider="test", model="test")

    result, note, _ = await rewrite_chunk(complete, source, "full", title="Privacy Guide", heading="Security")
    assert len(calls) == 2 and result == source and note.startswith("Kept original")
    assert "Privacy Guide" in calls[0].messages[-1].content and "Security" in calls[0].messages[-1].content
    assert "formal academic register" not in calls[0].messages[-1].content


@pytest.mark.parametrize("regression", [True, False])
async def test_low_naturalness_gets_one_reviewed_revision(client, monkeypatch, regression):
    original_json = conftest.fake_json
    drafts = ["We will utilize a secure repository.", "We will store the files securely."]
    reviews = []

    def review(task, req):
        data = original_json(task, req)
        if task.startswith("rewrite_validation"):
            reviews.append(req)
            if len(reviews) == 1:
                data["scores"]["naturalness"] = 40
            elif regression:
                data["scores"]["meaning_preserved"] = 75
        return data

    def generate(req):
        return drafts.pop(0)

    monkeypatch.setattr(conftest, "fake_json", review)
    monkeypatch.setattr(conftest, "fake_text", generate)
    headers = await register(client)
    files = {"file": ("guide.txt", b"Guide\nIntroduction\nWe will keep the files safe.", "text/plain")}
    created = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers)
    url = "/api/v1/rewrite/jobs/" + created.json()["id"]
    job = (await client.get(url, headers=headers)).json()
    section = job["sections"][0]
    assert job["status"] == "done" and len(reviews) == 2 and not drafts
    assert section["quality"]["passed"] is not regression
    assert job["quality"]["sections_passed"] == int(not regression)
    assert section.get("auto_revised", False) is not regression
    expected = "We will utilize a secure repository." if regression else "We will store the files securely."
    assert section["rewritten"] == expected
    assert expected in (await client.get(url + "/download?format=txt", headers=headers)).text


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


async def test_full_rewrite_recasts_near_copy_but_light_polish_keeps_it():
    original = ("What does the question mean? It asks whether you must follow privacy laws or security rules "
                "when collecting, storing, using, or sharing information about participants (for example, "
                "names, email addresses, contact details, survey answers, or research data).")
    near = ("What does the question mean? It inquires if you are required to follow privacy laws or security "
            "rules when collecting, storing, using, or sharing information about participants, such as names, "
            "email addresses, contact details, survey answers, or research data.")
    fresh = ("Do privacy laws or security rules apply when you collect, store, use or share "
             "participant information? Think about the research data and survey answers you handle, as well "
             "as names, email addresses and other contact details.")
    calls = []

    async def generate(req):
        calls.append(req)
        return SimpleNamespace(text=near if len(calls) == 1 else fresh, provider="test", model="test")

    result, note, _ = await rewrite_chunk(generate, original, "full")
    assert result == fresh and note is None and len(calls) == 2
    assert "Ask the underlying question directly" in calls[-1].messages[-1].content
    calls.clear()
    result, note, _ = await rewrite_chunk(generate, original, "light")
    assert result == near and note is None and len(calls) == 1


@pytest.mark.parametrize("presumes_answer", [True, False])
async def test_rewrite_separates_examples_without_presuming_an_obligation(presumes_answer):
    source = ("What does the question mean? It asks whether you must follow privacy laws or security rules "
              "when collecting, storing, using, or sharing information about participants (for example, names, "
              "email addresses, contact details, survey answers, or research data).")
    crowded = ("Do you need to follow privacy laws or security rules when you collect, store, use, or share "
               "participant information such as names, email addresses, contact details, survey answers, "
               "or research data?")
    revised = ("Do privacy laws or security rules apply when you collect, store, use or share participant data? "
               "This includes names, email addresses, contact details, survey answers and research data.")
    second = revised.replace("Do privacy", "Which privacy") if presumes_answer else revised
    outputs = iter([crowded, second])
    calls = []

    async def generate(req):
        calls.append(req.messages[-1].content)
        return SimpleNamespace(text=next(outputs), provider="test", model="test")

    text, note, _ = await rewrite_chunk(generate, source, "full")
    assert "answerable with yes or no" in calls[0]
    assert "End it before the list" in calls[1]
    assert text == (crowded if presumes_answer else revised)
    assert note is None


async def test_indirect_question_and_missing_legal_qualifier_get_targeted_repairs():
    intro = ("What does the question mean? It asks whether you must follow privacy laws or security rules "
             "when collecting, storing, using, or sharing information about participants (for example, "
             "names, email addresses, contact details, survey answers, or research data).")
    draft = ("What does the question ask? It inquires if you need to comply with privacy laws or security rules "
             "when you collect, store, use, or share information about participants, such as names, email "
             "addresses, contact details, survey answers, or research data.")
    direct = ("Do privacy laws or security rules apply when you collect, store, use or share participant data? "
              "That includes names, email addresses, other contact details, survey answers and research data.")
    laws = ("Identify the laws that apply based on where participants are located and where the organization "
            "operates. Examples may include GDPR for qualifying EU/EEA personal-data processing and India's "
            "Digital Personal Data Protection Act, 2023, subject to its applicable commencement and rules.")
    qualified = ("Start with two questions: Where are the participants based, and where does your organization "
                 "operate? The GDPR may apply to qualifying EU/EEA personal-data processing. India's Digital "
                 "Personal Data Protection Act, 2023, may also apply, subject to its commencement dates and rules.")
    definite = qualified.replace("may also apply", "also applies").replace("may apply", "applies")
    outputs = iter([draft, direct, definite, qualified])
    requests = []

    async def generate(req):
        requests.append(req.messages[-1].content)
        return SimpleNamespace(text=next(outputs), provider="test", model="test")

    assert (await rewrite_chunk(generate, intro, "full"))[:2] == (direct, None)
    assert "Put examples in a separate sentence" in requests[-1]
    assert (await rewrite_chunk(generate, laws, "full", heading="Table 1: Applicable laws"))[:2] == (qualified, None)
    assert "Start with the practical step" in requests[-1]
    assert "may, subject to" in requests[-1] and definite in requests[-1]


async def test_unchanged_prose_cannot_pass_full_rewrite(client, fake_llm, monkeypatch):
    original = ("Explain what data is collected, why it is needed, how it will be used, who may access it, "
                "and how long it will be kept. Obtain consent or identify another valid legal basis where required.")
    headers = await register(client)
    files = {"file": ("privacy.txt", f"Privacy\nIntroduction\n{original}".encode(), "text/plain")}
    created = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers)
    url = "/api/v1/rewrite/jobs/" + created.json()["id"]
    job = (await client.get(url, headers=headers)).json()
    section = job["sections"][0]
    assert len([c for c in fake_llm.calls if c.task == "paper_rewrite"]) == 2
    assert section["kept_original"] and section["rewritten"] == original
    assert "Kept original" in section["chunks"][0]["note"]
    assert section["quality"] == {"status": "retained"} and job["quality"] is None
    assert not any(c.task.startswith("rewrite_validation") for c in fake_llm.calls)
    assert original in (await client.get(url + "/download?format=txt", headers=headers)).text
    retry = url + "/sections/0/validate"
    assert (await client.post(retry, headers=headers)).status_code == 422
    fresh = ("Tell people what information you collect and why. Explain who may see it, what you'll do with it "
             "and how long you'll keep it. Where required, obtain consent or identify another lawful basis.")
    monkeypatch.setattr(conftest, "fake_text", lambda _: fresh)
    result = (await client.post(retry, headers=headers)).json()
    assert result["sections"][0]["rewritten"] == fresh and result["quality"]["sections_checked"] == 1
    assert not result["sections"][0].get("kept_original")
    edited = await client.patch(url + "/sections/0", headers=headers, json={"rewritten": "My own wording."})
    assert not edited.json()["sections"][0].get("kept_original")


@pytest.fixture
def paper_drafts(monkeypatch):
    def rewrite(req):
        return {
            "Abstract": "Choosing a process can be difficult. We rank the options using 6 criteria.",
            "I. Introduction": ("Several technologies fall under additive manufacturing [1], [2]. "
                                "For 5 alloys, costs and limitations vary widely by technology.\n\n"
                                "### A. Scope\n\nWe focus only on scoring."),
            "II. Conclusion": "The method is transparent.",
        }[req.messages[-1].content.split("Section or cell: ")[1].splitlines()[0]]

    monkeypatch.setattr(conftest, "fake_text", rewrite)


async def test_rewrite_job_end_to_end(client, paper_drafts):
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


@pytest.mark.parametrize("invalid_review", [False, True])
async def test_review_falls_back_only_for_provider_failure(client, fake_llm, monkeypatch, invalid_review):
    from app.services.llm.router import get_router

    groq = conftest.FakeProvider()
    groq.name, groq.is_local = "groq", False
    local = conftest.FakeProvider()
    get_router().providers.update(groq=groq, ollama=local)
    original = groq.complete

    async def first(req, model):
        response = await original(req, model)
        if req.json_mode:
            response.text = "{}" if invalid_review else response.text.replace('"pass"', '"needs_improvement"')
        return response

    monkeypatch.setattr(groq, "complete", first)
    headers = await register(client)
    files = {"file": ("guide.txt", b"Guide\nIntroduction\nThis is very important.", "text/plain")}
    created = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers)
    job = (await client.get("/api/v1/rewrite/jobs/" + created.json()["id"], headers=headers)).json()
    assert job["status"] == "done"
    assert not local.calls
    assert [r.task for r in groq.calls] == ["rewrite_validation_groq"]
    assert [r.task for r in fake_llm.calls] == (["paper_rewrite", "rewrite_validation_openai"] if invalid_review
                                                else ["paper_rewrite", "paper_rewrite"])
    assert all(r.max_tokens == 1800 for r in [*fake_llm.calls, *groq.calls] if r.json_mode)
    assert job["sections"][0]["quality"]["passed"] == invalid_review


async def test_recheck_improves_section_using_prior_feedback(client, fake_llm, paper_drafts):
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
