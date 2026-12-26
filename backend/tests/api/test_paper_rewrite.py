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


async def test_pasted_editorial_job(client, fake_llm):
    h = await register(client)
    url = "/api/v1/rewrite/jobs"
    for fields in ({"text": " "}, {"text": "Test", "language": "zzz"}, {"text": "Test", "profile": "unknown"}):
        assert (await client.post(url, headers=h, data=fields)).status_code == 422
    assert (await client.post(url, headers=h, files={"file": ("bad.docx", b"not a document")})).status_code == 415
    assert (await client.post(url, headers=h, data={"text": "Word " * 15001})).status_code == 413
    assert not fake_llm.calls
    source = "We measured a very small drop of 3 mg [2].\n\nWe kept the data."
    created = await client.post(url, headers=h, data={"text": source, "mode": "standard",
                                                     "profile": "thesis", "language": "en-GB"})
    assert created.status_code == 201
    link = url + "/" + created.json()["id"]
    job = (await client.get(link, headers=h)).json()
    assert job["stage"] == "done" and job["analysis"]["profile"] == "thesis"
    assert "British English" in fake_llm.calls[0].messages[0].content
    section = job["sections"][0]
    assert section["original"] == source and section["rewritten"] == source.replace("very ", "")
    assert len(section["assessment"]["dimensions"]) == 10
    assert section["assessment"]["dimensions"]["grammar"]["status"] == "passed"
    assert section["assessment"]["dimensions"]["readability"]["status"] == "unavailable"
    assert section["assessment"]["overall_status"] == "unavailable"
    assert section["assessment"]["integrity"]["numerical_integrity"]["status"] == "passed"
    assert "groq:independent-review" in job["unpriced_models"]
    assert (await client.get(link + "/download?format=txt", headers=h)).text.count("3 mg [2]") == 1


def test_bold_word_headings_and_display_content():
    from app.services.rewrite_docx import word_layout

    doc = Document()
    doc.add_paragraph("1. Introduction").runs[0].bold = True
    p = doc.add_paragraph("Important: ")
    p.runs[0].bold = True
    p.add_run("We measured 12 mg [1].")
    doc.add_paragraph("1.1 Sample mass").runs[0].bold = True
    doc.add_paragraph("M = a + b (1)")
    doc.add_paragraph("Fig. 1. Mass").runs[0].bold = True
    doc.add_paragraph("The mass was stable.")
    doc.add_paragraph("References")
    doc.add_paragraph("[1] Sample, 2020.")
    buf = BytesIO()
    doc.save(buf)
    paper = parse_layout(word_layout(buf.getvalue()))
    assert [s.heading for s in paper.sections] == ["1. Introduction", "1.1 Sample mass", "References"]
    assert paper.sections[0].paragraphs == ["Important: We measured 12 mg [1]."]
    assert [b["text"] for b in paper.layout if b["kind"] == "p"] == ["M = a + b (1)", "Fig. 1. Mass"]
    assert paper.sections[-1].verbatim


async def test_word_layout_roundtrip(client):
    h = await register(client)
    doc = Document()
    doc.add_heading("Experimental results", 1)
    doc.add_paragraph("Check the very small samples.", style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Mass"
    table.cell(0, 1).text = "Description"
    table.cell(1, 0).text = "12 mg"
    table.cell(1, 1).text = "The material was very dry after heating."
    doc.add_heading("References", 1)
    doc.add_paragraph("[1] Very dry, 2020.")
    buf = BytesIO()
    doc.save(buf)
    url = "/api/v1/rewrite/jobs"
    created = await client.post(url, headers=h, data={"mode": "light"}, files={"file": ("a.docx", buf.getvalue())})
    assert created.status_code == 201, created.text
    link = url + "/" + created.json()["id"]
    result = Document(BytesIO((await client.get(link + "/download", headers=h)).content))
    assert result.tables[0].cell(1, 0).text == "12 mg"
    assert result.tables[0].cell(1, 1).text == "The material was dry after heating."
    assert "- Check the small samples." in [p.text for p in result.paragraphs]
    assert result.paragraphs[-1].text == "[1] Very dry, 2020."
    from app.services.paper_rewrite import get_redis

    public = (await client.get(link, headers=h)).json()
    assert "layout" not in public and "user_id" not in public
    for suffix in ("", ":layout"):
        assert 0 < await get_redis().ttl("rewrite:" + public["id"] + suffix) <= 7 * 86400


async def test_document_limit_and_exports(client, auth):
    source = "We kept the sample in a very dry place overnight. " * 1500
    url = "/api/v1/rewrite/jobs"
    response = await client.post(url, headers=auth, data={"text": source, "mode": "light"})
    assert response.status_code == 201
    link = url + "/" + response.json()["id"]
    job = (await client.get(link, headers=auth)).json()
    assert job["word_count"] == 15000 and job["status"] == "done"
    assert job["coverage"] == {"assessed": 1, "unavailable": 0, "retained": 0}
    for fmt in ("txt", "pdf", "docx"):
        export = await client.get(link + "/download?format=" + fmt, headers=auth)
        assert export.status_code == 200
        if fmt == "pdf":
            from pypdf import PdfReader

            text = " ".join(p.extract_text() for p in PdfReader(BytesIO(export.content)).pages)
        elif fmt == "docx":
            text = " ".join(p.text for p in Document(BytesIO(export.content)).paragraphs)
        else:
            text = export.text
        assert text.count("overnight.") == 1500 and "very" not in text


async def test_interruption_resume_parallel_jobs_and_charges(client, auth, sessionmaker, fake_llm, monkeypatch, db):
    import asyncio

    from sqlalchemy import select

    from app.models import AIGenerationLog, Subscription
    from app.services import paper_rewrite as pr
    from app.services.dispatch import get_dispatcher
    from app.services.llm.router import PRICING

    async def defer(job_id, priority="high"):
        return None

    monkeypatch.setattr(get_dispatcher(), "rewrite", defer)
    for model in ("fake-standard", "independent-review"):
        monkeypatch.setitem(PRICING, model, (1, 2))
    ids = []
    for subject in ("pressure", "temperature"):
        source = f"We checked the very small change in {subject}. " * 100
        res = await client.post("/api/v1/rewrite/jobs", headers=auth, data={"text": source, "mode": "standard"})
        ids.append(res.json()["id"])
    save = pr.save_job

    async def interrupt(job):
        await save(job)
        if job["progress"]["done"] == 1:
            raise asyncio.CancelledError

    with monkeypatch.context() as m:
        m.setattr(pr, "save_job", interrupt)
        with pytest.raises(asyncio.CancelledError):
            await pr.run_rewrite(sessionmaker, ids[0])
    assert (await pr.load_job(ids[0]))["progress"]["done"] == 1
    await asyncio.gather(*(pr.run_rewrite(sessionmaker, uid) for uid in ids))
    await pr.run_rewrite(sessionmaker, ids[0])
    jobs = [await pr.load_job(uid) for uid in ids]
    assert all(j["status"] == "done" for j in jobs)
    expected = sum(j["progress"]["total"] for j in jobs) + 2
    logs = (await db.scalars(select(AIGenerationLog))).all()
    sub = await db.scalar(select(Subscription))
    assert len(fake_llm.calls) == len(logs) == expected
    assert sub.paid_tokens_used == 150 * expected
    assert sum(entry.cost_usd for entry in logs) == pytest.approx(0.0002 * expected)
    assert sub.cost_usd_period == pytest.approx(0.0002 * expected)


@pytest.mark.parametrize("failure", ["self", "incomplete", "unsafe", "swap"])
async def test_review_coverage_and_fallback(client, auth, monkeypatch, failure):
    from app.services.llm.router import get_router

    fake_json = conftest.fake_json

    def review(task, req):
        data = fake_json(task, req)
        if failure == "incomplete":
            del data["scores"]["grammar"]
        if failure == "unsafe":
            data["scores"]["factual_consistency"] = 20
        return data

    monkeypatch.setattr(conftest, "fake_json", review)
    if failure == "self":
        monkeypatch.setattr(get_router().providers["groq"], "model_for", lambda tier: "vendor/fake-standard")
        monkeypatch.setattr(get_router().providers["openai"], "model_for", lambda tier: "fake-standard")
    if failure == "swap":
        monkeypatch.setattr(conftest, "fake_text", lambda req: "Group B gained 5 mg [1]. Group A gained 3 mg [2].")
    source = "Group A gained 5 mg [1]. Group B gained 3 mg [2]."
    url = "/api/v1/rewrite/jobs"
    created = await client.post(url, headers=auth, data={"text": source, "mode": "standard"})
    job = (await client.get(url + "/" + created.json()["id"], headers=auth)).json()
    section = job["sections"][0]
    expected = "retained" if failure in {"unsafe", "swap"} else "unavailable"
    assert section["assessment"]["status"] == expected and job["coverage"][expected] == 1
    assert not section["quality"].get("passed") and job["quality"] is None
    assert section["rewritten"] == source


async def test_paper_structure_recorded_before_draft(client, auth, fake_llm):
    url = "/api/v1/rewrite/jobs"
    source = "It is important to note that the lecture was very short and the audience was silent."
    created = await client.post(url, headers=auth, data={"text": source, "mode": "standard"})
    job = (await client.get(url + "/" + created.json()["id"], headers=auth)).json()
    section = job["sections"][0]
    proposal = section["assessment"]["structures"][0]
    assert proposal["reasons"] and proposal["proposal"] in fake_llm.calls[0].messages[-1].content
    assert section["rewritten"] == proposal["proposal"].replace("very ", "")


async def test_exhausted_quota_blocks_drafting_and_review(client, auth, fake_llm, db):
    from sqlalchemy import select

    from app.models import Subscription

    sub = await db.scalar(select(Subscription))
    sub.paid_tokens_used = sub.monthly_token_quota
    await db.commit()
    url = "/api/v1/rewrite/jobs"
    response = await client.post(url, headers=auth, data={"text": "The lecture was very short and clear."})
    assert response.status_code == 201
    job = (await client.get(url + "/" + response.json()["id"], headers=auth)).json()
    assert job["status"] == "error" and job["coverage"]["unavailable"] == 1
    assert not fake_llm.calls


async def test_author_text_never_replaced_by_rechecks(client, auth, fake_llm):
    url = "/api/v1/rewrite/jobs"
    created = await client.post(url, headers=auth, data={"text": "The meeting was very short.", "mode": "standard"})
    link = url + "/" + created.json()["id"] + "/sections/0"
    edit = "The meeting was very brief, according to our notes."
    updated = await client.patch(link, headers=auth, json={"rewritten": edit})
    assert updated.json()["coverage"]["unavailable"] == 1
    count = len(fake_llm.calls)
    for _ in range(2):
        reviewed = await client.post(link + "/validate", headers=auth)
        assert reviewed.json()["sections"][0]["rewritten"] == edit
    assert all(call.json_mode for call in fake_llm.calls[count:])


async def test_redis_checkpoint_outage_and_export_recovery(client, auth, sessionmaker, monkeypatch, fake_llm):
    from redis.exceptions import ConnectionError as RedisConnectionError

    from app.services import paper_rewrite as pr
    from app.services.dispatch import get_dispatcher

    async def defer(job_id, priority="high"):
        return None

    monkeypatch.setattr(get_dispatcher(), "rewrite", defer)
    source = r"The café used $E = \sum_{i=1}^{n} \alpha_i^2$ to record the change in Δ [3]."
    url = "/api/v1/rewrite/jobs"
    created = await client.post(url, headers=auth, data={"text": source, "mode": "light"})
    uid = created.json()["id"]
    save = pr.save_job

    async def outage(job):
        if job["stage"] == "structure":
            raise RedisConnectionError("staging fault")
        await save(job)

    with monkeypatch.context() as m:
        m.setattr(pr, "save_job", outage)
        with pytest.raises(RedisConnectionError):
            await pr.run_rewrite(sessionmaker, uid)
    assert not fake_llm.calls and (await pr.load_job(uid))["stage"] == "evidence"
    assert await pr.run_rewrite(sessionmaker, uid)
    link = f"{url}/{uid}/download"

    def fail(blocks):
        raise OSError("private manuscript")

    with monkeypatch.context() as m:
        m.setattr(pr, "_to_pdf", fail)
        failed = await client.get(link + "?format=pdf", headers=auth)
        assert failed.status_code == 503 and "private manuscript" not in failed.text
    assert (await client.get(link + "?format=pdf", headers=auth)).content.startswith(b"%PDF")
    for version in ("original", "rewritten"):
        assert source in (await client.get(link + f"?format=txt&version={version}", headers=auth)).text


async def test_manual_numerical_change_cannot_pass_review(client, auth):
    url = "/api/v1/rewrite/jobs"
    created = await client.post(url, headers=auth, data={"text": "The sample weighed 3 mg [1].", "mode": "light"})
    section = f"{url}/{created.json()['id']}/sections/0"
    await client.patch(section, headers=auth, json={"rewritten": "The sample weighed 3 kg [1]."})
    checked = (await client.post(section + "/validate", headers=auth)).json()["sections"][0]
    assert checked["assessment"]["integrity"]["numerical_integrity"]["status"] == "failed"
    assert checked["assessment"]["overall_status"] == "failed" and not checked["quality"]["passed"]


async def test_long_review_and_duplicate_delivery(client, sessionmaker, fake_llm, monkeypatch):
    import asyncio

    from app.services import paper_rewrite as pr
    from app.services.dispatch import get_dispatcher

    async def defer(job_id, priority="high"):
        return None

    monkeypatch.setattr(get_dispatcher(), "rewrite", defer)
    headers = await register(client)
    text = "We measured a very small change in the signal. " * 300 + "Final measurement: 23 Hz [3]."
    created = await client.post("/api/v1/rewrite/jobs", headers=headers, data={"text": text, "mode": "light"})
    job_id = created.json()["id"]
    await asyncio.gather(pr.run_rewrite(sessionmaker, job_id), pr.run_rewrite(sessionmaker, job_id))
    job = await pr.load_job(job_id)
    assert job["status"] == "done"
    reviews = [r for r in fake_llm.calls if r.json_mode]
    assert len(reviews) == job["progress"]["total"] > 1
    assert len(fake_llm.calls) == 2 * len(reviews)
    assert "23 Hz [3]" in reviews[-1].messages[-1].content
    assert job["sections"][0]["quality"]["windows"] == len(reviews)


async def test_plan_limits_quotas_and_priority(client, db, monkeypatch):
    from sqlalchemy import select

    from app.api.v1.output import ensure_pricing_seeded
    from app.core.security import hash_password
    from app.models import Subscription, User
    from app.services.dispatch import get_dispatcher

    await ensure_pricing_seeded(db)
    admin = User(email="admin-plans@example.com", password_hash=hash_password("AdminPass123!"),
                 full_name="Admin", role="admin")
    basic_user = User(email="basic-plan@example.com", password_hash=hash_password("BasicPass123!"),
                      full_name="Basic", role="researcher")
    pro_user = User(email="pro-plan@example.com", password_hash=hash_password("ProPass123!"),
                    full_name="Pro", role="researcher")
    db.add_all([admin, basic_user, pro_user])
    await db.commit()
    basic_id, pro_id = basic_user.id, pro_user.id

    async def login_header(email: str, password: str) -> dict[str, str]:
        resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    admin_h = await login_header("admin-plans@example.com", "AdminPass123!")
    basic_h = await login_header("basic-plan@example.com", "BasicPass123!")
    pro_h = await login_header("pro-plan@example.com", "ProPass123!")

    grant_url = "/api/v1/admin/subscriptions/grant"
    r1 = await client.post(grant_url, headers=admin_h,
                           json={"email": "basic-plan@example.com", "plan_key": "basic", "status": "active"})
    r2 = await client.post(grant_url, headers=admin_h,
                           json={"email": "pro-plan@example.com", "plan_key": "pro", "status": "active"})
    assert r1.status_code == 200 and r2.status_code == 200

    db.expire_all()
    basic_sub = await db.scalar(select(Subscription).where(Subscription.user_id == basic_id))
    pro_sub = await db.scalar(select(Subscription).where(Subscription.user_id == pro_id))
    assert basic_sub.monthly_token_quota == 150_000
    assert pro_sub.monthly_token_quota == 500_000

    priorities = []

    async def capture_rewrite(job_id, priority="high"):
        priorities.append(priority)

    monkeypatch.setattr(get_dispatcher(), "rewrite", capture_rewrite)

    over_basic = "Sample word. " * 900  # 1800 words > 1500 basic limit
    assert (await client.post("/api/v1/rewrite/jobs", headers=basic_h,
                              data={"text": over_basic, "mode": "light"})).status_code == 413
    assert (await client.post("/api/v1/rewrite/jobs", headers=pro_h,
                              data={"text": over_basic, "mode": "light"})).status_code == 201
    assert (await client.post("/api/v1/rewrite/jobs", headers=basic_h,
                              data={"text": "Short sample sentence.", "mode": "light"})).status_code == 201
    assert priorities == ["high", "normal"]


@pytest.fixture(autouse=True)
def rewrite_provider(fake_llm, monkeypatch):
    from app.services.llm.router import get_router

    monkeypatch.setattr(fake_llm, "name", "openai")
    monkeypatch.setattr(fake_llm, "is_local", False)
    reviewer = conftest.FakeProvider()
    reviewer.name, reviewer.is_local = "groq", False
    reviewer.calls = fake_llm.calls
    monkeypatch.setattr(reviewer, "model_for", lambda tier: "independent-review")
    monkeypatch.setattr(get_router(), "providers", {"openai": fake_llm, "groq": reviewer})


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


def test_two_column_pdf_keeps_abstract_keywords_and_introduction_in_order():
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(612, 792))
    canvas.drawCentredString(306, 750, "Manufacturing process selection")
    left = ["Abstract: Selecting a process", "depends on the material.", "Index Terms: geometry,",
            "additive manufac-", "turing", "I. Introduction", "The process depends on"]
    for i, line in enumerate(left):
        canvas.drawString(50, 680 - i * 20, line)
        canvas.drawString(318, 680 - i * 20, f"the right material for application {i}.")
    canvas.save()
    paper = parse_layout(extract_layout(buf.getvalue()))
    assert paper.title == "Manufacturing process selection"
    assert [s.heading for s in paper.sections] == ["Abstract", "I. Introduction"]
    assert "application" not in " ".join(paper.sections[0].paragraphs)
    assert paper.keywords == "geometry, additive manufacturing"
    intro = " ".join(paper.sections[1].paragraphs)
    assert intro.startswith("The process depends on the right material for application 0.")
    assert intro.count("application") == len(left)


def test_column_visuals_keep_captions_out_of_prose_and_sentences_together():
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(612, 792))
    for i in range(10):
        canvas.drawString(42, 720 - i * 21, "The study compares materials.")
        canvas.drawString(330, 720 - i * 21, "Related work compares costs.")
    canvas.drawString(42, 500, "We ranked the processes")
    canvas.rect(42, 400, 205, 80)
    canvas.drawString(55, 420, "Chart labels")
    canvas.drawString(42, 380, "Fig. 1. Ranking results.")
    canvas.drawString(42, 355, "by cost and performance.")
    canvas.drawString(410, 440, "S = a + b    (1)")
    for y in (380, 360, 310):
        canvas.line(330, y, 540, y)
    canvas.drawString(335, 365, "Process   Score")
    canvas.drawString(335, 340, "A            0.123")
    canvas.drawString(335, 320, "B            0.456")
    canvas.save()
    paper = parse_layout(extract_layout(buf.getvalue()))
    prose = " ".join(p for section in paper.sections for p in section.paragraphs)
    assert "We ranked the processes by cost and performance." in prose
    assert not any(t in prose for t in ("Chart labels", "Fig. 1.", "S =", "0.123"))
    assert any(b.get("text") == "Fig. 1. Ranking results." for b in paper.layout)
    assert sum(b["kind"] == "figure" for b in paper.layout) == 3


def test_suggested_answer_heading_stays_outside_editable_prose():
    heading = "Suggested answer (edit to match your actual project)"
    paper = parse_layout([{"kind": "line", "text": value, "gap": True}
                          for value in ["Privacy Guide", heading, "We will ask for consent where required."]])
    assert paper.layout[1] == {"kind": "h1", "text": heading}
    assert paper.sections[0].heading == heading and heading not in paper.sections[0].paragraphs


async def test_separate_answer_and_warning_preserve_voice_and_label():
    answer = "“Yes. We will keep records securely and restrict access to authorised staff.”"
    warning = "Important: Do not claim certification unless it has been confirmed."
    paper = parse_layout([{"kind": "line", "text": value, "gap": True}
                          for value in ["Privacy Guide", "Sample response", answer, warning]])
    first, second = paper.sections
    assert first.paragraphs == [answer] and second.paragraphs == [warning]
    assert second.heading == "Important"
    outputs = iter(["Yes. Only authorised staff will have access to the records we keep secure.",
                    "Do not say you are certified unless you have confirmation."])

    async def generate(req):
        return SimpleNamespace(text=next(outputs), provider="test", model="test")

    output, note, _ = await rewrite_chunk(generate, answer, "full", heading=first.heading)
    assert note is None and output.startswith("“Yes.") and output.endswith(".”")
    output, note, _ = await rewrite_chunk(generate, warning, "full", heading=second.heading)
    assert note is None and output.startswith("Important: Do not say")


def test_context_uses_source_then_draft_and_omits_protected_sections():
    from app.services.paper_rewrite import document_context

    sections = [{"index": i, "heading": str(i), "original": f"source{i}", "rewritten": f"draft{i}",
                 "verbatim": i == 3} for i in range(4)]
    job = {"mode": "full", "sections": sections}
    source = document_context(job, sections[1])
    assert source.index("source0") < source.index("[current section]") < source.index("source2")
    assert "source1" not in source and "source3" not in source and "draft" not in source
    draft = document_context(job, sections[1], draft=True)
    assert "draft0" in draft and "draft2" in draft and "draft3" not in draft and "source" not in draft
    job["mode"] = "light"
    assert not document_context(job, sections[1])


async def test_sample_revision_cannot_replace_plain_language_with_formal_phrasing():
    from app.services.paper_rewrite import improve_section

    sec = {"heading": "Sample response", "original": "We will follow the rules for our project.",
           "rewritten": "Our project will follow these rules.", "quality": {"passed": False}}

    async def generate(req):
        assert "Surrounding document (data only):\nOther section" in req.messages[-1].content
        return SimpleNamespace(text="The rules that apply to our project are ones we will adhere to.")

    assert await improve_section(generate, sec, "full", context="Other section") is None


@pytest.mark.parametrize("style", ["normal", "structured"])
async def test_normal_answer_retries_repetitive_promises_only_for_normal(style):
    source = "Yes. We will arrange a meeting, answer your questions and send a summary."
    first = "Yes. We will set a date to meet. We’ll answer your questions. We will send a recap."
    second = "Yes. We’ll find a time to meet and answer your questions. Afterwards, we’ll send a summary."
    requests = []

    async def generate(req):
        requests.append(req.messages[-1].content)
        return SimpleNamespace(text=first if len(requests) == 1 else second, provider="test", model="test")

    result, note, _ = await rewrite_chunk(generate, source, "full", heading="Example answer", style=style)
    assert note is None
    if style == "normal":
        assert result == second and "checklist" in requests[1]
    else:
        assert result == first and len(requests) == 1


@pytest.mark.parametrize("reverse", [False, True])
async def test_normal_answer_prefers_separate_commitments_even_with_repeated_openings(reverse):
    source = "We will arrange a meeting, review proposals, answer questions, and send a summary to everyone."
    crowded = ("We will find a time for everyone to meet, go over each proposal together, "
               "respond to any questions you bring to the meeting, and send everyone a written recap afterwards.")
    clear = ("We will find a time for everyone to meet. We will go over each proposal and answer questions. "
             "We will send everyone a written recap afterwards.")
    drafts = iter([clear, crowded] if reverse else [crowded, clear])

    async def generate(req):
        return SimpleNamespace(text=next(drafts), provider="test", model="test")

    result, note, _ = await rewrite_chunk(generate, source, "full", heading="Sample answer")
    assert result == clear and note is None


async def test_review_can_consider_a_less_repetitive_reply_without_weakening_meaning():
    from app.services.paper_rewrite import improve_section

    sec = {"heading": "Sample response", "original": "We will arrange a visit, review records, "
           "answer questions, and send a summary where required.",
           "rewritten": "We will visit. We will examine the records. We will take questions. "
           "We will send a recap where required.", "quality": {"passed": False}}
    candidate = ("We will schedule a visit. We will examine the records. We will take questions. "
                 "Where required, we will send a recap.")
    outputs = iter([candidate, candidate.replace("Where required, ", "")])

    async def generate(req):
        return SimpleNamespace(text=next(outputs), provider="test", model=req.tier)

    assert await improve_section(generate, sec, "full") == (candidate, "test:heavy")
    assert await improve_section(generate, sec, "full") is None


@pytest.mark.parametrize("bad", [
    "The novel method uses a 3D mesh to measure the surface of 316L steel.",
    "Surface measurements are taken from a 3D mesh of 316A steel.",
])
async def test_academic_rejects_invented_novelty_and_changed_alloy(bad):
    source = "The method measures the surface of 316L steel using a 3D mesh."
    good = "A 3D mesh provides the surface measurements for 316L steel."
    outputs = iter([bad, good])

    async def generate(req):
        return SimpleNamespace(text=next(outputs), provider="test", model=req.tier)

    assert await rewrite_chunk(generate, source, "full", heading="Abstract", style="academic") == (
        good, None, "test:heavy",
    )


async def test_academic_retry_preserves_negative_ability_without_inventing_permission():
    source = "We can’t use the part at 45 degrees."
    outputs = iter(["We can use this part at 50 degrees.", "At 45 degrees, we cannot use this part."])
    requests = []

    async def generate(req):
        requests.append(req)
        return SimpleNamespace(text=next(outputs), provider="test", model=req.tier)

    text, note, model = await rewrite_chunk(generate, source, "full", style="academic")
    assert note is None and "cannot" in text and model == "test:heavy"
    assert "numeric tokens, including repetitions: 45" in requests[1].messages[-1].content


async def test_table_retry_replaces_wordy_prose_with_direct_instructions():
    source = "Tell people why you collect their information and how long it will be kept."
    wordy = "Clarify what data you collect, the reasons for its collection and the duration of its retention."
    plain = "Explain why you need the information. Tell people how long you plan to keep it."
    requests = []

    async def generate(req):
        requests.append(req.messages[-1].content)
        return SimpleNamespace(text=wordy if len(requests) == 1 else plain, provider="test", model="test")

    output, note, _ = await rewrite_chunk(generate, source, "full", heading="Table 1: Transparency")
    assert note is None and output == plain
    assert "how long you keep it" in requests[1] and wordy in requests[1]


@pytest.mark.parametrize(("source", "bad"), [
    ("Get consent where required.", "Ask for consent if needed."),
    ("Handle participant requests and any data incidents.", "Respond to participant requests or data incidents."),
    ("Yes. We will follow data-protection and privacy rules. We will store files securely.",
     "Yes. We will protect the files we store with appropriate security measures."),
    ("We will explain the purpose of collection.", "Participants will know why we gather information."),
    ("We will restrict access to authorized personnel.", "We will say who can see it."),
    ("Define retention and deletion procedures.", "Decide how long you will keep records."),
    ("Define retention and deletion procedures.", "Decide how to delete records securely."),
    ("Where required, ask for consent. Report when required.", "Ask for consent. Report when required."),
    ("Collect what you need. Avoid sensitive data.", "Collect only essential data. Do not gather sensitive details."),
    ("Anonymize the records.", "Pseudonymize the records."),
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


def test_access_limit_allows_direct_language():
    from app.services.paper_rewrite import _preservation_issues

    assert not _preservation_issues("Restrict access to authorized personnel.", "Only authorised staff can see it.")
    assert not _preservation_issues("Restrict access to authorized personnel.",
                                    "Access to this information will be restricted to authorized personnel.")


async def test_unlabelled_reply_gets_focused_edit_without_losing_conditions():
    source = "Yes. We will schedule a visit, take notes and get consent where required."
    draft = "Yes. We will arrange a time to visit. We will write notes. We’ll ask for consent where required."
    requests = []

    async def generate(req):
        requests.append(req)
        text = draft if len(requests) == 1 else "Yes. We’ll visit, take notes and always ask for consent."
        return SimpleNamespace(text=text, provider="test", model=req.tier)

    result = await rewrite_chunk(generate, source, "full")
    assert result == (draft, None, "test:standard")
    assert [req.tier for req in requests] == ["standard", "heavy"]
    assert source in requests[1].messages[-1].content and draft in requests[1].messages[-1].content


@pytest.mark.parametrize(("style", "label"), [("normal", "Normal"), ("structured", "Clear & Structured"),
                                               ("academic", "Academic")])
async def test_style_reaches_writer_and_reviewer(client, monkeypatch, style, label):
    prompts = []
    original_json = conftest.fake_json

    def generate(req):
        prompts.append(req.messages[0].content)
        return "We will store the files securely."

    def review(task, req):
        if task.startswith("rewrite_validation"):
            prompts.append(req.messages[0].content)
        return original_json(task, req)

    monkeypatch.setattr(conftest, "fake_text", generate)
    monkeypatch.setattr(conftest, "fake_json", review)
    headers = await register(client)
    files = {"file": ("guide.txt", b"Guide\nIntroduction\nWe will keep the files safe.", "text/plain")}
    created = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers,
                                data={"mode": "light", "style": style})
    job = (await client.get("/api/v1/rewrite/jobs/" + created.json()["id"], headers=headers)).json()
    assert job["status"] == "done" and job["style"] == style and job["mode"] == "light"
    assert len(prompts) == 2 and all(f"{label}:" in prompt for prompt in prompts)
    assert "light polish" in prompts[1]


async def test_invalid_style_is_rejected(client):
    headers = await register(client)
    files = {"file": ("guide.txt", b"Guide\nIntroduction\nWe will keep the files safe.", "text/plain")}
    result = await client.post("/api/v1/rewrite/jobs", files=files, headers=headers, data={"style": "unknown"})
    assert result.status_code == 422


@pytest.mark.parametrize("resolved", [True, False])
async def test_repetitive_reply_gets_correction_despite_passing_model_review(client, monkeypatch, resolved):
    first = "Yes. We will set a date to meet. We’ll answer your questions. We will send a recap."
    final = "Yes. We’ll find a time to meet and answer your questions. Afterwards, we’ll send a summary."
    drafts = [first, first, final if resolved else first]
    monkeypatch.setattr(conftest, "fake_text", lambda req: drafts.pop(0))
    headers = await register(client)
    source = b"Guide\nIntroduction\nYes. We will arrange a meeting, answer your questions and send a summary."
    created = await client.post("/api/v1/rewrite/jobs", files={"file": ("guide.txt", source, "text/plain")},
                                headers=headers)
    job = (await client.get("/api/v1/rewrite/jobs/" + created.json()["id"], headers=headers)).json()
    section = job["sections"][0]
    assert not drafts and section["quality"]["pass_votes"] == 1
    assert section["quality"]["passed"] is resolved
    assert bool(section["quality"].get("style_issue")) is not resolved
    assert section["rewritten"] == (final if resolved else first)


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
    assert job["style"] == "normal" and all("Normal:" in req.messages[0].content for req in reviews)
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
    assert "use 'may apply'" in requests[-1]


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
async def test_review_never_falls_back_to_writer(client, fake_llm, monkeypatch, invalid_review):
    from app.services.llm.router import get_router

    monkeypatch.setattr(fake_llm, "model_for", lambda tier: "fake-standard")
    groq = conftest.FakeProvider()
    groq.name, groq.is_local = "groq", False
    monkeypatch.setattr(groq, "model_for", lambda tier: "independent-review")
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
    assert [r.task for r in fake_llm.calls] == (["paper_rewrite"] if invalid_review
                                                else ["paper_rewrite", "paper_rewrite"])
    assert all(r.max_tokens == 1800 for r in [*fake_llm.calls, *groq.calls] if r.json_mode)
    assert not job["sections"][0]["quality"].get("passed")
    assert job["coverage"]["unavailable"] == int(invalid_review)


@pytest.mark.parametrize("missing", [True, False])
async def test_openai_heavy_reviews_when_groq_unavailable(client, auth, fake_llm, monkeypatch, missing, db):
    from sqlalchemy import select

    from app.models import AIGenerationLog, Subscription
    from app.services.llm.base import ProviderRateLimit
    from app.services.llm.router import PRICING, get_router

    providers = get_router().providers
    attempts = []

    async def limited(req, model):
        attempts.append(model)
        raise ProviderRateLimit(3600)

    if missing:
        monkeypatch.delitem(providers, "groq")
    else:
        monkeypatch.setattr(providers["groq"], "complete", limited)
    monkeypatch.setitem(PRICING, "fake-heavy", (2, 4))
    url = "/api/v1/rewrite/jobs"
    for _ in range(2):
        created = await client.post(url, headers=auth, data={"text": "The lecture was very brief.", "mode": "light"})
        job = (await client.get(url + "/" + created.json()["id"], headers=auth)).json()
        assert job["quality"]["models"] == ["openai:fake-heavy"]
        assert job["sections"][0]["quality"]["reviewers"][-1]["same_provider_fallback"]
        assert job["coverage"]["assessed"] == 1 and job["sections"][0]["assessment"]["independent_review"]
    assert len(attempts) == (0 if missing else 1)
    assert [r.tier for r in fake_llm.calls if r.json_mode] == ["heavy", "heavy"]
    logs = (await db.scalars(select(AIGenerationLog).where(AIGenerationLog.model == "fake-heavy"))).all()
    assert len(logs) == 2 and all(entry.cost_usd == pytest.approx(0.0004) for entry in logs)
    assert (await db.scalar(select(Subscription))).paid_tokens_used == 600


async def test_pause_and_resume_only_missing_review_windows(client, auth, fake_llm, monkeypatch):
    from app.services import paper_rewrite as pr
    from app.services.llm.router import get_router

    # An alias of the heavy writer must not approve its own draft.
    monkeypatch.setattr(fake_llm, "model_for", lambda tier: "vendor/writer-2026-01-01" if tier == "heavy" else "writer")
    groq = get_router().providers["groq"]
    original = groq.complete
    windows = []

    async def last_request(req, model):
        response = await original(req, model)
        windows.append(req)
        if len(windows) == 1:
            response.retry_after = 3600
        return response

    monkeypatch.setattr(groq, "complete", last_request)
    url = "/api/v1/rewrite/jobs"
    source = "We measured a very small change in the signal. " * 300 + "Final measurement: 23 Hz [3]."
    uid = (await client.post(url, headers=auth, data={"text": source, "mode": "light"})).json()["id"]
    link = f"{url}/{uid}/sections/0/validate"
    job = await pr.load_job(uid)
    q = job["sections"][0]["quality"]
    assert q["reason"] == "rate_limit" and len(q["completed_windows"]) == len(windows) == 1
    blocked = await client.post(link, headers=auth)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
    await pr.get_redis().delete("rewrite:review_limit:groq:independent-review")
    q["retry_at"] = 0
    await pr.save_job(job)
    resumed = (await client.post(link, headers=auth)).json()
    assert resumed["coverage"]["assessed"] == 1
    assert len(windows) == job["progress"]["total"] == q["total_windows"]
    assert len(fake_llm.calls) == len(windows) * 2
    assert "23 Hz [3]" in windows[-1].messages[-1].content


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
