"""Synthetic release samples. Retain the pytest tmp_path outputs for manual inspection."""

import io
import json
import zipfile

import pytest
from docx import Document

from tests import conftest
from tests.api.test_research_workflows import API, run


@pytest.mark.parametrize(("case", "approach", "argument"), [
    ("empirical", "Empirical study", "The synthetic log records three observations before and two after filtering."),
    ("humanities", "Archival interpretation", "Catalogue headings frame the archive as a record of ownership."),
    ("publication", "Thesis by publication", "The two example papers use incompatible definitions of a record."),
    ("paper", None, "A synthetic catalogue illustrates why version labels matter for comparison."),
])
async def test_offline_handoff(client, auth, http_mock, monkeypatch, tmp_path, case, approach, argument):
    def reviewer(task, req):
        if task == "coverage_batch":
            return {"quotes": [json.loads(req.messages[-1].content)["text"][:100]], "findings": []}
        if task == "coverage_compare":
            return {"retain": [0], "findings": []}
        if task == "plan_research":
            return {"problem_statement": "How should changes in records be interpreted?"}
        if task == "build_outline":
            return {"sections": [{"key": "introduction", "points": ["Define the unit of analysis"]}]}
        raise AssertionError(f"Unexpected model task: {task}")

    monkeypatch.setattr(conftest, "fake_json", reviewer)
    data = {"title": f"Synthetic {case} walkthrough", "topic": "Interpreting changes in example records",
            "domain": "Information studies", "keywords": ["records", "interpretation"], "paper_type": "journal"}
    if approach:
        data.update(paper_type="thesis", thesis_profile={"approach": approach})

    async def prepare():
        response = await client.post(f"{API}/projects", headers=auth, json=data)
        assert response.status_code == 201, response.text
        project = response.json()
        assert not project["venue"] and not (project["thesis_profile"] or {}).get("institution")
        pid = project["id"]
        url = f"{API}/projects/{pid}"
        source = await client.post(f"{url}/sources", headers=auth, json={
            "provider": "upload", "title": "Synthetic catalogue", "authors": ["Example Author"],
            "year": 2024, "abstract": argument,
        })
        assert source.is_success, source.text
        hit = (await client.post(f"{url}/search", headers=auth, json={
            "library_only": True, "query": "Synthetic catalogue",
        })).json()["records"][0]
        assert hit["source_id"] == source.json()["id"]
        ref = (await client.post(f"{API}/sources/{hit['source_id']}/reference", headers=auth)).json()
        if case == "humanities":
            draft = (b"# Catalogue reading\nThe register preserves the order of acquisition."
                     b"\n## Marginalia\nInk differs.")
            upload = await client.post(f"{url}/documents", headers=auth, data={"purpose": "draft"},
                                       files={"file": ("archive.md", draft, "text/markdown")})
            path = f"{url}/drafts/{upload.json()['id']}"
            parts = (await client.get(f"{path}/preview", headers=auth)).json()["sections"]
            imported = await client.post(f"{path}/import", headers=auth, json={"sections": parts})
            assert len(imported.json()["section_ids"]) == 2
        outline = await run(client, auth, pid, "outline")
        if approach:
            additions = {
                "publication_overview": "Overview of included papers", "publication_synthesis": "Cross-paper synthesis",
            } if case == "publication" else {}
            applied = await client.post(f"{url}/outline/{outline['id']}/apply", headers=auth,
                                        json={"guidance_keys": ["methodology"], "additions": additions})
            assert applied.status_code == 204, applied.text
        sections = (await client.get(f"{url}/sections", headers=auth)).json()
        for section in sections:
            if section["content_text"] or section["key"] in ("keywords", "references"):
                continue
            text = {
                "abstract": "Synthetic demonstration only. This is not a research submission.",
                "introduction": f'Example record <span data-cite="{ref["cite_key"]}">[1]</span>.',
                "methodology": approach or "Compare the two versions of a synthetic record.",
                "publication_overview": "Paper A counts entries. Paper B counts collections. Both are fictional.",
                "publication_synthesis": "Entry counts cannot be pooled with collection counts.",
                "findings": argument, "experiments": argument,
            }.get(section["key"], f"Illustrative {section['title'].lower()} for the {case} example.")
            saved = await client.patch(f"{API}/sections/{section['id']}", headers=auth,
                                       json={"content_html": f"<p>{text}</p>"})
            assert saved.status_code == 200, saved.text
        return pid

    async def freeze(pid, name):
        url = f"{API}/projects/{pid}"
        review = (await run(client, auth, pid, "review", mode="coverage"))["result"]
        report = (await client.get(f"{API}/reviews/{review['review_id']}", headers=auth)).json()
        assert review["coverage"] == "finished" and not report["metrics"]["stale"]
        checks = (await client.get(f"{url}/submission-checklist", headers=auth)).json()
        assert not checks["broken_citations"] and checks["references"] == 1
        assert all(s["coverage"] == "reviewed" for s in checks["sections"] if s["words"])
        options = {"format": "docx"}
        preview = (await client.post(f"{url}/handoff/preview", headers=auth, json=options)).json()
        package = await client.post(f"{url}/handoff", headers=auth, json={
            "options": options, "preview_token": preview["preview_token"], "confirmed": True,
        })
        assert package.status_code == 201, package.text
        file = await client.get(f"{API}/exports/{package.json()['id']}/download", headers=auth)
        assert file.status_code == 200
        with zipfile.ZipFile(io.BytesIO(file.content)) as bundle:
            assert bundle.testzip() is None
            checklist = json.loads(bundle.read("checklist.json"))
            assert checklist["coverage"] == "finished" and not checklist["coverage_stale"]
            bib = bundle.read("references.bib")
            assert b"Synthetic catalogue" in bib
            doc = Document(io.BytesIO(bundle.read("manuscript.docx")))
        text = "\n".join(p.text for p in doc.paragraphs)
        assert argument in text and "Synthetic catalogue" in text
        assert ("TOC " in doc.element.xml) == bool(approach)
        if case == "humanities":
            assert "The register preserves the order of acquisition." in text and "Ink differs." in text
        if case == "publication":
            assert text.index("Overview of included papers") < text.index(argument)
            assert text.index(argument) < text.index("Cross-paper synthesis")
            assert "Entry counts cannot be pooled" in text
        (tmp_path / f"{name}.zip").write_bytes(file.content)
        (tmp_path / f"{name}-coverage.json").write_text(json.dumps(report, indent=2))
        (tmp_path / f"{name}-checklist.json").write_text(json.dumps(checks, indent=2))
        return text, bib, checks["rules"]

    original = await prepare()
    text, bib, rules = await freeze(original, case)
    assert not rules
    if case == "empirical":
        copy = await prepare()
        url = f"{API}/projects/{copy}"

        async def authored_state():
            sections = (await client.get(f"{url}/sections", headers=auth)).json()
            sources = (await client.get(f"{url}/sources", headers=auth)).json()
            refs = (await client.get(f"{url}/references", headers=auth)).json()
            return [(s["key"], s["content_html"], s["version"]) for s in sections], sources, refs

        before = await authored_state()
        upload = await client.post(f"{url}/documents", headers=auth, data={"purpose": "guidelines"},
                                   files={"file": ("rules.txt", b"Body font: 12 pt.\nMargins: 3 cm", "text/plain")})
        document = (await client.get(f"{url}/documents", headers=auth)).json()[0]
        assert document["id"] == upload.json()["id"]
        rule = next(r for r in document["outline_data"]["candidates"] if r["name"] == "Font size")
        outline = await run(client, auth, copy, "outline", confirmed_rules=[{**rule, "document_id": document["id"]}])
        applied = await client.post(f"{url}/outline/{outline['id']}/apply", headers=auth,
                                    json={"guidance_keys": ["introduction"]})
        assert applied.status_code == 204, applied.text
        profile = await client.patch(url, headers=auth, json={"thesis_profile": {"institution": "Example Institute"}})
        assert profile.json()["thesis_profile"]["approach"] == approach
        assert await authored_state() == before
        revised, bibliography, rules = await freeze(copy, "empirical-guidelines")
        assert {r["value"]: r["status"] for r in rules} == {
            "12 pt": "confirmed for planning", "Margins: 3 cm": "unconfirmed",
        }
        assert bib == bibliography
        assert revised == text.replace("Test Author\n", "Test Author\nExample Institute\n", 1)
    assert all(call.request.url.host == "ollama.test" for call in http_mock.calls)
