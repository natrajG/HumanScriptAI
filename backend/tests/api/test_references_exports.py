import io
import json
import zipfile

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import select

from app.models import User
from tests.conftest import DOI_A, DOI_B, PROJECT, hdr, register

API = "/api/v1"


@pytest.mark.parametrize("doi", [DOI_A, None])
async def test_editor_search_reuses_source_and_exports_one_entry(client, auth, project, doi):
    url = f"{API}/projects/{project['id']}"
    paper = {"title": "Editor citation study", "provider": "crossref", "external_id": "record-1",
             "authors": ["Ada Lovelace"], "year": 2021, "doi": doi}
    source = (await client.post(f"{url}/sources", headers=auth, json=paper)).json()
    again = (await client.post(f"{url}/sources", headers=auth, json=paper)).json()
    assert source["id"] == again["id"]
    hit = (await client.post(f"{url}/search", headers=auth, json={
        "query": "Editor citation", "library_only": True})).json()["records"][0]
    assert hit["source_id"] == source["id"]
    endpoint = f"{API}/sources/{hit['source_id']}/reference"
    ref = (await client.post(endpoint, headers=auth)).json()
    assert (await client.post(endpoint, headers=auth)).json()["id"] == ref["id"]
    formats = (await client.get(f"{API}/references/{ref['id']}/formats", headers=auth)).json()
    assert set(formats) == {"apa", "acm", "ieee", "elsevier", "springer", "bibtex"}
    assert "Lovelace, A. (2021)" in formats["apa"]
    assert formats["bibtex"].startswith("@article{" + ref["cite_key"] + ",")
    sections = (await client.get(f"{url}/sections", headers=auth)).json()
    chip = f'<span data-cite="{ref["cite_key"]}" class="citation">[author]</span>'
    saved = await client.patch(f"{API}/sections/{sections[2]['id']}", headers=auth, json={
        "content_html": f"<p>First {chip}. Second {chip}.</p>"})
    assert saved.status_code == 200 and saved.json()["content_html"].count("data-cite") == 2
    preview = (await client.get(f"{url}/preview", headers=auth)).json()["content"]
    assert preview.count(paper["title"]) == 1


async def test_reference_lifecycle(client, auth, project):
    pid = project["id"]
    r = await client.post(f"{API}/projects/{pid}/references/from-doi", headers=auth, json={"doi": DOI_A})
    assert r.status_code == 201, r.text
    ref = r.json()
    assert ref["verification_status"] == "verified" and ref["title"].startswith("Retrieval-Augmented")
    missing = await client.post(f"{API}/projects/{pid}/references/from-doi", headers=auth,
                                json={"doi": "10.9999/nope"})
    assert missing.status_code in (404, 422)

    # Manual entry with a wrong DOI-title pairing is flagged, never silently fixed.
    r = await client.post(f"{API}/projects/{pid}/references", headers=auth, json={
        "title": "Completely Different Paper About Gardening", "authors": ["Bob Nobody"], "year": 2023,
        "doi": DOI_B})
    assert r.status_code == 201, r.text
    dup = await client.post(f"{API}/projects/{pid}/references", headers=auth,
                            json={"title": "Anything", "doi": f"https://doi.org/{DOI_A}"})
    assert dup.status_code == 409
    bad = r.json()
    assert bad["verification_status"] == "unverified"
    v = (await client.post(f"{API}/references/{bad['id']}/verify", headers=auth)).json()
    assert v["verification_status"] in ("suspicious", "mismatch")
    assert v["title"] == "Completely Different Paper About Gardening"

    # Title duplicates (no DOI) are merged and citations in the text are re-pointed to the survivor.
    keys = []
    for _ in range(2):
        x = await client.post(f"{API}/projects/{pid}/references", headers=auth, json={
            "title": "An Unpublished Technical Report on Grounding", "authors": ["Ada Lovelace"], "year": 2021})
        keys.append(x.json()["cite_key"])
    assert keys[0] != keys[1]
    sec = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()[2]
    await client.patch(f"{API}/sections/{sec['id']}", headers=auth, json={
        "content_html": f'<p>Claim <span data-cite="{keys[1]}" class="citation">[1]</span>.</p>'})
    d = (await client.post(f"{API}/projects/{pid}/references/dedupe", headers=auth)).json()
    assert d["merged"] == [{"removed": keys[1], "kept": keys[0]}]
    sec = (await client.get(f"{API}/sections/{sec['id']}", headers=auth)).json()
    assert f'data-cite="{keys[0]}"' in sec["content_html"]

    refs = (await client.get(f"{API}/projects/{pid}/references", headers=auth)).json()
    assert all(x["formatted"] for x in refs)
    bib = await client.get(f"{API}/projects/{pid}/references.bib", headers=auth)
    assert bib.status_code == 200 and "@inproceedings{" in bib.text


async def test_cited_reference_cannot_be_deleted_without_force(client, auth, project):
    pid = project["id"]
    ref = (await client.post(f"{API}/projects/{pid}/references/from-doi", headers=auth, json={"doi": DOI_A})).json()
    sec = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()[2]
    html = f'<p>Retrieval reduces hallucination <span data-cite="{ref["cite_key"]}" class="citation">[1]</span>.</p>'
    assert (await client.patch(f"{API}/sections/{sec['id']}", headers=auth,
                               json={"content_html": html})).status_code == 200
    assert (await client.delete(f"{API}/references/{ref['id']}", headers=auth)).status_code == 409
    assert (await client.delete(f"{API}/references/{ref['id']}?force=true", headers=auth)).status_code == 204


async def fill_paper(client, auth, pid):
    ref = (await client.post(f"{API}/projects/{pid}/references/from-doi", headers=auth, json={"doi": DOI_A})).json()
    secs = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()
    for s in secs:
        if s["key"] in ("keywords", "references"):
            continue
        html = (f"<p>{s['title']} text. Retrieval-augmented generation reduces unsupported claims "
                f'<span data-cite="{ref["cite_key"]}" class="citation">[1]</span>.</p>')
        edit = await client.patch(f"{API}/sections/{s['id']}", headers=auth, json={"content_html": html})
        assert edit.status_code == 200, edit.text
    return secs


@pytest.mark.parametrize("anonymous", [False, True])
async def test_freeze_thesis_and_anonymous_paper(client, auth, anonymous):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    if not anonymous:
        data.update(paper_type="thesis", thesis_profile={"institution": "College of History"})
    project = (await client.post(f"{API}/projects", headers=auth, json=data)).json()
    url = f"{API}/projects/{project['id']}"
    path = f"{url}/handoff"
    sections = await fill_paper(client, auth, project["id"])
    intro = next(s for s in sections if s["key"] == "introduction")
    section = f"{API}/sections/{intro['id']}"
    await client.patch(section, headers=auth, json={"author_notes": "Private field notes"})
    if anonymous:
        ack = (await client.post(f"{url}/sections", headers=auth, json={"title": "Acknowledgments"})).json()
        await client.patch(f"{API}/sections/{ack['id']}", headers=auth, json={"content_html": "<p>Private thanks</p>"})
    reader = hdr(await register(client, "review@example.org"))
    assert (await client.get(path, headers=reader)).status_code == 404
    await client.post(f"{url}/authors", headers=auth, json={
        "name": "Feedback Reader", "email": "review@example.org", "role": "reviewer"})
    comment = (await client.post(f"{url}/comments", headers=reader, json={
        "body": "Private reviewer request", "section_id": intro["id"]})).json()
    options = {"format": "docx", "anonymous": anonymous, "decisions": {"permissions": "reviewed"},
               "supplements": [{"name": "Test Author.csv", "text": "sample,count\nA,42\n"}]}
    preview = (await client.post(f"{path}/preview", headers=auth, json=options)).json()
    assert preview["checklist"]["open_feedback"] == 1
    assert ("Test Author" not in preview["manuscript"]) == anonymous
    freeze = {"preview_token": preview["preview_token"], "options": options, "confirmed": True}
    assert (await client.post(path, headers=reader, json=freeze)).status_code == 403
    assert (await client.post(path, headers=auth, json={**freeze, "confirmed": False})).status_code == 422
    changed = {**options, "supplements": []}
    assert (await client.post(path, headers=auth, json={**freeze, "options": changed})).status_code == 409
    await client.patch(f"{API}/comments/{comment['id']}", headers=reader, json={"resolved": True})
    assert (await client.post(path, headers=auth, json=freeze)).status_code == 409
    preview = (await client.post(f"{path}/preview", headers=auth, json=options)).json()
    freeze["preview_token"] = preview["preview_token"]
    response = await client.post(path, headers=auth, json=freeze)
    assert response.status_code == 201, response.text
    item = response.json()
    history = (await client.get(path, headers=reader)).json()
    assert history["packages"] == [item] and history["revision"] == item["package_revision"]
    download = f"{API}/exports/{item['id']}/download"
    outsider = hdr(await register(client, "outside@example.org"))
    assert (await client.get(download, headers=outsider)).status_code == 404
    original = (await client.get(download, headers=reader)).content
    bundle = zipfile.ZipFile(io.BytesIO(original))
    supplement = "support/file-1.csv" if anonymous else "support/1-Test Author.csv"
    assert set(bundle.namelist()) == {"manuscript.docx", "checklist.json", "references.bib", supplement}
    assert bundle.read(supplement).decode() == options["supplements"][0]["text"]
    assert DOI_A in bundle.read("references.bib").decode()
    checks = json.loads(bundle.read("checklist.json"))
    assert checks.pop("frozen_at") and checks == preview["checklist"]
    assert checks["manual_decisions"]["permissions"] == "reviewed"
    assert checks["manual_decisions"]["ethics_approval"] == "pending" and checks["open_feedback"] == 0
    assert checks["revision"] == item["package_revision"] and checks["skipped_or_outdated_sections"] > 0
    doc = zipfile.ZipFile(io.BytesIO(bundle.read("manuscript.docx")))
    content = b" ".join(doc.read(name) for name in doc.namelist()) + bundle.read("checklist.json")
    assert b"Introduction text." in content and b"Private" not in content and b"Feedback Reader" not in content
    if anonymous:
        assert b"Test Author" not in content and b"author@example.org" not in content
    else:
        assert b"College of History" in content and b"Test Author" in content
    await client.patch(section, headers=auth, json={"content_html": "<p>New revision.</p>"})
    assert (await client.post(path, headers=auth, json=freeze)).status_code == 409
    refreshed = (await client.get(path, headers=auth)).json()
    assert refreshed["revision"] != item["package_revision"]
    assert (await client.get(download, headers=auth)).content == original


async def test_handoff_rejects_project_files_and_invalid_supplements(client, auth, project):
    path = f"{API}/projects/{project['id']}/handoff/preview"
    for invalid in ({"document_ids": ["private"]}, {"decisions": {"ethics_approval": "approved"}},
                    {"supplements": [{"name": "../data.txt", "text": "bad"}]},
                    {"supplements": [{"name": "paper.txt", "text": "%PDF-1.7"}]}):
        assert (await client.post(path, headers=auth, json={"format": "pdf", **invalid})).status_code == 422


async def test_anonymous_pdf_flags_prose_and_checks_metadata(client, auth, project):
    url = f"{API}/projects/{project['id']}"
    path = f"{url}/handoff"
    section = (await client.get(f"{url}/sections", headers=auth)).json()[2]
    await client.patch(f"{API}/sections/{section['id']}", headers=auth, json={
        "content_html": '<p>Test Author collected observations <span data-cite="unknown">[1]</span>.</p>'})
    options = {"format": "pdf", "anonymous": True}
    preview = (await client.post(f"{path}/preview", headers=auth, json=options)).json()
    assert preview["checklist"]["broken_citations"] == 1
    assert any("Possible author identity" in w for w in preview["warnings"])
    result = await client.post(path, headers=auth, json={
        "options": options, "preview_token": preview["preview_token"], "confirmed": True})
    assert result.status_code == 201, result.text
    archive = await client.get(f"{API}/exports/{result.json()['id']}/download", headers=auth)
    pdf = zipfile.ZipFile(io.BytesIO(archive.content)).read("manuscript.pdf")
    assert not PdfReader(io.BytesIO(pdf)).metadata.author


async def test_thesis_pdf_and_latex_share_saved_preview_and_warn_on_revision(client, auth):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    project = (await client.post(f"{API}/projects", headers=auth, json={
        **data, "paper_type": "thesis", "citation_style": "apa", "thesis_profile": {"degree": "PhD"},
    })).json()
    url = f"{API}/projects/{project['id']}"
    sections = await fill_paper(client, auth, project["id"])
    checks = (await client.get(f"{url}/submission-checklist", headers=auth)).json()
    decision = await client.post(f"{url}/submission-checklist/judgment", headers=auth, json={
        "revision": checks["revision"], "outcome": "reviewed", "note": "Private review text.",
    })
    assert decision.status_code == 204
    intro = next(s for s in sections if s["key"] == "introduction")
    await client.patch(f"{API}/sections/{intro['id']}", headers=auth, json={"content_html": "<p>Updated intro.</p>"})
    preview = (await client.get(f"{url}/preview?format=latex", headers=auth)).json()
    assert any("scientific review is stale" in w for w in preview["warnings"])
    for fmt in ("pdf", "latex"):
        export = (await client.post(f"{url}/exports", headers=auth, json={"format": fmt})).json()
        assert export["status"] == "ready", export
        assert any("scientific review is stale" in w for w in export["warnings"])
        file = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
        if fmt == "latex":
            bundle = zipfile.ZipFile(io.BytesIO(file.content))
            assert DOI_A in bundle.read("references.bib").decode()
            text = bundle.read("main.tex").decode()
            assert text == preview["content"] and "LuaLaTeX" in " ".join(export["warnings"])
            assert r"Lovelace \& Turing, 2023" in text
        else:
            pages = PdfReader(io.BytesIO(file.content)).pages
            text = "\n".join(p.extract_text() for p in pages)
            assert "Contents" in text and "Lovelace & Turing, 2023" in text
            assert "Standard PDF fonts" in " ".join(export["warnings"])
        assert text.index("PhD") < text.index("Abstract text.") < text.index("Updated intro.") < text.index(DOI_A)
        assert text.count(DOI_A) == 1 and "Private review text" not in text


@pytest.mark.parametrize(("kind", "layout", "intro"), [
    ("thesis", "thesis", "1 Introduction"),
    ("journal", "general", "1 Introduction"),
    ("thesis_chapter", "general", "1 Introduction"),
    ("conference", "ieee", "I. Introduction"),
    ("conference", "acm", "1 Introduction"),
    ("conference", "springer", "1 Introduction"),
    ("journal", "elsevier", "1 Introduction"),
    ("journal", "apa", "Introduction"),
])
async def test_saved_manuscript_preview_and_docx_without_destination(client, auth, kind, layout, intro):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type=kind, template=layout, keywords=["Retrieval", "Evaluation"],
                citation_style="apa" if layout in ("general", "thesis") else layout)
    if kind == "thesis":
        data["thesis_profile"] = {"approach": "Empirical benchmark study"}
    response = await client.post(f"{API}/projects", headers=auth, json=data)
    assert response.status_code == 201, response.text
    project = response.json()
    assert not project["venue"] and project["template"] == layout
    url = f"{API}/projects/{project['id']}"
    sections = await fill_paper(client, auth, project["id"])
    preview = (await client.get(f"{url}/preview", headers=auth)).json()
    assert not preview["warnings"]
    export = (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()
    assert export["status"] == "ready" and export["template"] == layout
    download = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
    doc = Document(io.BytesIO(download.content))
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert headings == [line[3:] for line in preview["content"].splitlines()
                        if line.startswith("## ") and line != "## Contents"]
    assert intro in headings and headings[-1] == "References"
    assert ("TOC " in doc.element.xml) == (kind == "thesis")
    for text in (preview["content"], "\n".join(p.text for p in doc.paragraphs)):
        assert text.count(DOI_A) == 1 and "Retrieval, Evaluation" in text
        assert text.index("Abstract text.") < text.index(intro) < text.index("References") < text.index(DOI_A)
        if kind == "thesis":
            assert text.index("Abstract text.") < text.index("Contents") < text.index(intro)
        for section in sections:
            if section["key"] not in ("keywords", "references"):
                assert f"{section['title']} text." in text
        assert ("Lovelace & Turing, 2023" if data["citation_style"] == "apa" else "[1]") in text


async def test_exports_all_formats(client, auth, project, storage):
    pid = project["id"]
    await fill_paper(client, auth, pid)
    for fmt, check in [
        ("docx", lambda b: b[:2] == b"PK"),
        ("pdf", lambda b: b.startswith(b"%PDF")),
        ("latex", lambda b: any(n.endswith(".tex") for n in zipfile.ZipFile(io.BytesIO(b)).namelist())),
        ("bibtex", lambda b: b"@inproceedings" in b),
        ("markdown", lambda b: b"# Measuring Citation Faithfulness" in b),
    ]:
        r = await client.post(f"{API}/projects/{pid}/exports", headers=auth, json={"format": fmt})
        assert r.status_code == 202, r.text
        exp = (await client.get(f"{API}/exports/{r.json()['id']}", headers=auth)).json()
        assert exp["status"] == "ready", exp
        dl = await client.get(f"{API}/exports/{exp['id']}/download", headers=auth)
        assert dl.status_code == 200 and check(dl.content), fmt
    prev = await client.get(f"{API}/projects/{pid}/preview?format=latex", headers=auth)
    assert prev.status_code == 200


async def test_transparency_dashboard_usage(client, auth, project):
    pid = project["id"]
    sec = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()[2]
    await client.post(f"{API}/projects/{pid}/runs", headers=auth,
                      json={"workflow": "discovery", "params": {"providers": ["crossref"]}})
    await client.post(f"{API}/sections/{sec['id']}/ai/write", headers=auth, json={"action": "generate"})
    t = (await client.get(f"{API}/projects/{pid}/transparency", headers=auth)).json()
    assert t["agents"] and t["local_share"] == 1.0 and t["venue_policy"]["template"]
    u = (await client.get(f"{API}/usage", headers=auth)).json()
    assert u["local_tokens_used"] > 0 and u["paid_tokens_used"] == 0
    assert (await client.get(f"{API}/dashboard", headers=auth)).status_code == 200
    assert (await client.get(f"{API}/admin/stats", headers=auth)).status_code == 403
    tpl = (await client.get(f"{API}/templates", headers=auth)).json()
    assert {"ieee", "acm", "springer", "elsevier", "apa"} <= {x["key"] for x in tpl}


async def test_pricing_public_and_admin_update(client, sessionmaker):
    public = await client.get(f"{API}/pricing")
    assert public.status_code == 200
    plans = public.json()
    assert any(p["plan_key"] == "free" for p in plans)

    reg = await client.post(f"{API}/auth/register", json={
        "email": "admin@example.org", "password": "AdminPass123!", "full_name": "Admin"})
    assert reg.status_code == 201
    tok = reg.json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    async with sessionmaker() as db:
        u = await db.scalar(select(User).where(User.email == "admin@example.org"))
        assert u is not None
        u.role = "admin"
        await db.commit()

    payload = {
        "plan_key": "pro",
        "name": "Pro",
        "description": "Updated by admin",
        "currency": "USD",
        "monthly_price_usd": 21,
        "yearly_price_usd": 99,
        "monthly_word_limit": 60000,
        "per_input_word_limit": 3500,
        "features": ["All AI models", "Priority"],
        "is_active": True,
        "sort_order": 2,
    }
    upd = await client.post(f"{API}/admin/pricing", headers=headers, json=payload)
    assert upd.status_code == 200, upd.text
    assert upd.json()["monthly_price_usd"] == 21
