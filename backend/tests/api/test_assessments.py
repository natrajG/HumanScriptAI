import hashlib
from datetime import UTC, datetime, timedelta

from app.models import AssessmentJob
from app.services.dispatch import Dispatcher, get_dispatcher, set_dispatcher
from tests.conftest import PROJECT, hdr, register
from tests.unit.test_assessments import PROSE


async def _snapshot(client, headers):
    r = await client.post(
        "/api/v1/assessments/snapshots", json={"text": "Introduction\n\n" + PROSE * 8}, headers=headers
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_external_comparison_options_do_not_fall_back_to_local_jobs(client, auth, project):
    snap = await client.post("/api/v1/assessments/snapshots", headers=auth,
                             json={"project_id": project["id"], "text": PROSE})
    path = f"/api/v1/assessments/snapshots/{snap.json()['id']}/jobs"
    local = {"engines": ["similarity"], "comparison": {"document_ids": []}, "extraction_confirmed": True}
    for options in ({"provider": "external"}, {"engines": ["similarity", "external"]},
                    {"comparison": {"document_ids": [], "search_web": True}}):
        response = await client.post(path, headers=auth, json={**local, **options})
        assert response.status_code == 422
    assert (await client.get(path, headers=auth)).json() == []


async def test_local_comparison_scope_exclusions_history_and_reports(client, auth, project, storage):
    url = f"/api/v1/projects/{project['id']}"
    quote = "The authors compared eight samples against a separate control group"
    reference = "An example bibliography entry with eight or more words"
    text = f'{PROSE}\n\n"{quote}" [1]\n\nReferences\n\n{reference}'
    snap = (await client.post("/api/v1/assessments/snapshots", headers=auth,
                              json={"project_id": project["id"], "text": text})).json()
    path = f"/api/v1/assessments/snapshots/{snap['id']}/jobs"

    async def upload(base, purpose):
        response = await client.post(f"{base}/documents", headers=auth, data={"purpose": purpose},
                                     files={"file": ("evidence.txt", f"{quote}\n{reference}".encode(), "text/plain")})
        assert response.status_code == 202
        return response.json()["id"]

    doc = await upload(url, "evidence")
    notes = await upload(url, "notes")
    other = (await client.post("/api/v1/projects", json=PROJECT, headers=auth)).json()
    foreign = await upload(f"/api/v1/projects/{other['id']}", "evidence")

    async def run(ids, **options):
        return await client.post(path, headers=auth, json={
            "engines": ["similarity"], "extraction_confirmed": True,
            "comparison": {"document_ids": ids, "permission_confirmed": True, **options},
        })

    assert (await run([foreign])).status_code == 422
    assert (await run([notes])).status_code == 422
    assert (await run([doc], permission_confirmed=False)).status_code == 422
    empty = (await run([])).json()[0]
    assert empty["result"]["percent"] is None and doc in empty["configuration"]["comparison"]["excluded_documents"]
    original = (await run([doc])).json()[0]
    assert original["result"]["percent"] == 0
    assert {s["kind"] for s in original["result"]["excluded"]} >= {"quotation", "reference"}
    assert (await run([doc])).json()[0]["id"] == original["id"]
    updated = (await run([doc], include_quotations=True, include_references=True)).json()[0]
    assert updated["id"] != original["id"]
    assert updated["result"]["matched_words"] == len(quote.split()) + len(reference.split())
    assert updated["result"]["sources"][0]["matches"][0]["excerpt"] == quote
    for fmt, magic in [("pdf", b"%PDF"), ("docx", b"PK"), ("json", b"{")]:
        r = await client.get(f"/api/v1/assessments/jobs/{updated['id']}/download?format={fmt}", headers=auth)
        assert r.status_code == 200 and r.content.startswith(magic)
    storage.objects[f"documents/{project['id']}/{doc}"] = b"changed source"
    failed = (await run([doc], include_references=True)).json()[0]
    assert failed["status"] == "failed" and failed["result"] is None


async def test_separate_jobs_history_reports_feedback_and_delete(client):
    h = hdr(await register(client))
    snap = await _snapshot(client, h)
    sid = snap["id"]
    body = {"extraction_confirmed": True, "required_sections": ["Introduction"], "max_words": 100}
    r = await client.post(f"/api/v1/assessments/snapshots/{sid}/jobs", json=body, headers=h)
    assert r.status_code == 202, r.text
    jobs = r.json()
    assert {j["engine"] for j in jobs} == {"quality", "indicators"}
    assert all(j["status"] == "succeeded" for j in jobs), jobs
    assert len({j["id"] for j in jobs}) == 2
    repeat = await client.post(f"/api/v1/assessments/snapshots/{sid}/jobs", json=body, headers=h)
    assert {j["id"] for j in repeat.json()} == {j["id"] for j in jobs}
    assert len((await client.get("/api/v1/assessments/snapshots", headers=h)).json()) == 1
    quality = next(j for j in jobs if j["engine"] == "quality")
    assert quality["result"]["content_hash"] == hashlib.sha256(snap["text"].encode()).hexdigest()
    for fmt, magic in [("pdf", b"%PDF"), ("docx", b"PK"), ("json", b"{")]:
        r = await client.get(f"/api/v1/assessments/jobs/{quality['id']}/download?format={fmt}", headers=h)
        assert r.status_code == 200 and r.content.startswith(magic), r.text[:100]
    fid = quality["result"]["findings"][0]["id"]
    r = await client.post(
        f"/api/v1/assessments/jobs/{quality['id']}/feedback", json={"finding_id": fid, "verdict": "helpful"}, headers=h
    )
    assert r.status_code == 201 and r.json()["used_for_training"] is False
    assert (await client.get(f"/api/v1/assessments/snapshots/{sid}", headers=h)).json()["text"] == snap["text"]
    other = hdr(await register(client, email="outsider@example.org"))
    for path in (
        f"/snapshots/{sid}",
        f"/snapshots/{sid}/jobs",
        f"/jobs/{quality['id']}",
        f"/jobs/{quality['id']}/download",
    ):
        assert (await client.get("/api/v1/assessments" + path, headers=other)).status_code == 404
    assert (await client.post(f"/api/v1/assessments/snapshots/{sid}/jobs", json=body, headers=other)).status_code == 404
    assert (await client.delete(f"/api/v1/assessments/snapshots/{sid}", headers=h)).status_code == 204
    assert (await client.get(f"/api/v1/assessments/jobs/{quality['id']}", headers=h)).status_code == 404


async def test_saved_version_and_cross_project_isolation(client):
    h = hdr(await register(client))
    p = (await client.post("/api/v1/projects", json=PROJECT, headers=h)).json()
    sections = (await client.get(f"/api/v1/projects/{p['id']}/sections", headers=h)).json()
    sec = sections[0]
    await client.patch(f"/api/v1/sections/{sec['id']}", json={"content_html": f"<p>{PROSE}</p>"}, headers=h)
    versions = (await client.get(f"/api/v1/sections/{sec['id']}/versions", headers=h)).json()
    v = versions[0]
    await client.patch(f"/api/v1/sections/{sec['id']}", json={"content_html": "<p>New version</p>"}, headers=h)
    r = await client.post(
        "/api/v1/assessments/snapshots", json={"section_id": sec["id"], "version_id": v["id"]}, headers=h
    )
    assert r.status_code == 201, r.text
    assert "New version" not in r.json()["text"] and PROSE.strip() in r.json()["text"]
    assert r.json()["source"]["version"] == v["version"]
    sid = r.json()["id"]
    jobs = await client.post(f"/api/v1/assessments/snapshots/{sid}/jobs", headers=h,
                             json={"extraction_confirmed": True})
    indicator = next(j for j in jobs.json() if j["engine"] == "indicators")
    checklist = (await client.get(f"/api/v1/projects/{p['id']}/submission-checklist", headers=h)).json()
    assert [(j["snapshot_id"], j["id"]) for j in checklist["indicators"]] == [(sid, indicator["id"])]
    assert (await client.get(f"/api/v1/sections/{sec['id']}", headers=h)).json()["content_text"] == "New version"
    other = hdr(await register(client, email="another@example.org"))
    assert (
        await client.post("/api/v1/assessments/snapshots", json={"section_id": sec["id"]}, headers=other)
    ).status_code == 404
    assert (await client.get(f"/api/v1/assessments/snapshots?project_id={p['id']}", headers=other)).status_code == 404


async def test_queue_cancellation_retry_and_failure(client, sessionmaker, monkeypatch):
    h = hdr(await register(client))
    snap = await _snapshot(client, h)

    class QueueOnly(Dispatcher):
        async def assessment(self, job_id):
            pass

    original = get_dispatcher()
    set_dispatcher(QueueOnly())
    try:
        r = await client.post(
            f"/api/v1/assessments/snapshots/{snap['id']}/jobs",
            json={"engines": ["indicators"], "extraction_confirmed": True},
            headers=h,
        )
        job = r.json()[0]
        assert job["status"] == "queued"
        path = f"/api/v1/assessments/jobs/{job['id']}"
        assert (await client.get(path + "/download", headers=h)).status_code == 409
        assert (await client.post(path + "/cancel", headers=h)).json()["status"] == "cancelled"
        import uuid

        from app.services.assessment.jobs import run_assessment

        await run_assessment(sessionmaker, uuid.UUID(job["id"]))
        assert (await client.get(path, headers=h)).json()["status"] == "cancelled"
        set_dispatcher(original)
        assert (await client.post(path + "/retry", headers=h)).json()["status"] == "succeeded"
        assert (await client.post(path + "/retry", headers=h)).status_code == 409
        async with sessionmaker() as db:
            row = await db.get(AssessmentJob, uuid.UUID(job["id"]))
            row.status, row.updated_at = "running", datetime.now(UTC) - timedelta(minutes=10)
            await db.commit()
        from app.services.assessment.indicators import ExperimentalIndicator

        def fail(*args, **kwargs):
            raise TimeoutError("private document must not appear in API error")

        monkeypatch.setattr(ExperimentalIndicator, "assess", fail)
        r = await client.post(path + "/retry", headers=h)
        assert r.json()["status"] == "failed"
        assert "private document" not in r.json()["error"]
    finally:
        set_dispatcher(original)


async def test_validation_and_quota(client, monkeypatch):
    from app.core.config import settings

    h = hdr(await register(client))
    snap = await _snapshot(client, h)
    path = f"/api/v1/assessments/snapshots/{snap['id']}/jobs"
    assert (await client.post(path, json={}, headers=h)).status_code == 422
    assert (
        await client.post(path, json={"extraction_confirmed": True, "excluded_segments": ["unknown"]}, headers=h)
    ).status_code == 422
    monkeypatch.setattr(settings, "assessment_daily_jobs", 2)
    assert (await client.post(path, json={"extraction_confirmed": True}, headers=h)).status_code == 202
    assert (
        await client.post(path, json={"extraction_confirmed": True, "language": "te"}, headers=h)
    ).status_code == 429
    assert (
        await client.post(
            "/api/v1/assessments/uploads", files={"file": ("x.txt", PROSE.encode(), "text/plain")}, headers=h
        )
    ).status_code == 201


async def test_dispatch_failures_are_visible_and_bounded(client):
    h = hdr(await register(client))
    snap = await _snapshot(client, h)

    class UnavailableQueue(Dispatcher):
        async def assessment(self, job_id):
            raise ConnectionError("private broker configuration")

    original = get_dispatcher()
    set_dispatcher(UnavailableQueue())
    try:
        r = await client.post(
            f"/api/v1/assessments/snapshots/{snap['id']}/jobs",
            json={"engines": ["indicators"], "extraction_confirmed": True},
            headers=h,
        )
        job = r.json()[0]
        assert job["status"] == "failed" and job["attempts"] == 1
        assert "private broker" not in job["error"]
        path = f"/api/v1/assessments/jobs/{job['id']}/retry"
        for attempt in (2, 3):
            r = await client.post(path, headers=h)
            assert r.json()["status"] == "failed" and r.json()["attempts"] == attempt
        assert (await client.post(path, headers=h)).status_code == 409
    finally:
        set_dispatcher(original)
