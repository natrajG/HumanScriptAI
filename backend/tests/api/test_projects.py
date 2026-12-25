import base64
import io

from docx import Document

from app.services.documents import DOCX_TYPE
from tests.conftest import PROJECT, hdr, register

API = "/api/v1"


async def sections(client, pid, auth):
    r = await client.get(f"{API}/projects/{pid}/sections", headers=auth)
    assert r.status_code == 200
    return r.json()


async def test_create_project_with_default_outline(client, auth, project):
    secs = await sections(client, project["id"], auth)
    keys = [s["key"] for s in secs]
    assert keys[:3] == ["abstract", "keywords", "introduction"] and "references" in keys and len(keys) == 16
    lst = (await client.get(f"{API}/projects", headers=auth)).json()
    assert len(lst) == 1 and lst[0]["title"] == PROJECT["title"]


async def test_docx_draft_preview_correct_import_and_reload(client, auth, project):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    pid = (await client.post(f"{API}/projects", headers=auth, json={**data, "paper_type": "thesis"})).json()["id"]
    url = f"{API}/projects/{pid}"
    intro = (await sections(client, pid, auth))[1]
    await client.patch(f"{API}/sections/{intro['id']}", headers=auth, json={"content_html": "<p>My chapter.</p>"})
    before = await sections(client, pid, auth)
    doc = Document()
    doc.add_heading("Chapter 1: Archives", 1)
    doc.add_paragraph("Evidence (Singh, 2022).")
    doc.add_heading("1.1 Catalogue", 2)
    doc.add_paragraph("Original [12] and [@unverified].")
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
                           "AScY42YAAAAASUVORK5CYII=")
    doc.add_picture(io.BytesIO(png))
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Sample inventory"
    file = io.BytesIO()
    doc.save(file)
    upload = await client.post(f"{url}/documents", headers=auth, data={"purpose": "draft"},
                               files={"file": ("archive.docx", file.getvalue(), DOCX_TYPE)})
    did = upload.json()["id"]
    path = f"{url}/drafts/{did}"
    wrong = f"{API}/projects/{project['id']}/drafts/{did}"
    assert (await client.get(f"{wrong}/preview", headers=auth)).status_code == 404
    preview = (await client.get(f"{path}/preview", headers=auth)).json()
    parts = preview["sections"]
    assert [(s["title"], s["level"]) for s in parts] == [("Archives", 1), ("Catalogue", 2)]
    assert preview["citations"] == ["(Singh, 2022)", "[12]", "[@unverified]"]
    assert "Figure omitted" in preview["figures"][0] and any("Tables" in w for w in preview["warnings"])
    assert "Sample inventory" in parts[1]["text"]
    parts[1]["level"] = 3
    assert (await client.post(f"{path}/import", headers=auth, json={"sections": parts})).status_code == 422
    assert await sections(client, pid, auth) == before
    parts[1].update(level=2, title="Revised title", text=parts[1]["text"] + "\n<script>literal</script>")
    response = await client.post(f"{path}/import", headers=auth, json={"sections": parts})
    assert response.status_code == 201, response.text
    assert (await client.post(f"{path}/import", headers=auth, json={"sections": parts})).status_code == 409
    after = await sections(client, pid, auth)
    assert len(after) == len(before) + 2 and after[1] == before[1]
    parent, child, refs = after[-3:]
    assert refs["key"] == "references" and child["parent_id"] == parent["id"]
    assert child["title"] == "Revised title" and child["number"] == "7.1"
    assert "&lt;script&gt;" in child["content_html"] and "data-cite" not in child["content_html"]
    assert "Unresolved" in child["author_notes"] and "figures" in child["author_notes"]
    versions = (await client.get(f"{API}/sections/{child['id']}/versions", headers=auth)).json()
    assert versions[0]["version"] == 1 and did in versions[0]["summary"]
    assert (await client.get(f"{path}/original", headers=auth)).content == file.getvalue()
    assert (await client.get(f"{url}/sources", headers=auth)).json() == []
    await client.post(f"{url}/runs", headers=auth, json={"workflow": "outline"})
    assert (await sections(client, pid, auth))[-2]["content_html"] == child["content_html"]
    export = (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()
    output = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
    text = "\n".join(p.text for p in Document(io.BytesIO(output.content)).paragraphs)
    assert "7.1 Revised title" in text and "Original [12]" in text and "My chapter." in text


async def test_pasted_draft_requires_editor_and_correct_purpose(client, auth, project):
    url = f"{API}/projects/{project['id']}"
    viewer = hdr(await register(client, "reader@example.org"))
    await client.post(f"{url}/authors", headers=auth,
                      json={"name": "Reader", "email": "reader@example.org", "role": "viewer"})
    text = b"# First\n100 people participated\n## Detail\nMore\nReferences\n1. Smith, J. (2020). Sample."
    files = {"file": ("Pasted draft.txt", text, "text/plain")}
    for purpose in ("notes", "draft"):
        upload = await client.post(f"{url}/documents", headers=auth, data={"purpose": purpose}, files=files)
        path = f"{url}/drafts/{upload.json()['id']}"
        if purpose == "notes":
            assert (await client.get(f"{path}/preview", headers=auth)).status_code == 404
    for route in ("original", "preview"):
        assert (await client.get(f"{path}/{route}", headers=viewer)).status_code == 403
    parts = (await client.get(f"{path}/preview", headers=auth)).json()["sections"]
    assert [p["level"] for p in parts] == [1, 1, 1]
    assert parts[0]["text"] == "100 people participated" and parts[2]["text"].startswith("1. Smith")
    assert (await client.post(f"{path}/import", headers=viewer, json={"sections": parts})).status_code == 403
    parts[1]["level"] = 2
    assert (await client.post(f"{path}/import", headers=auth, json={"sections": parts})).status_code == 422
    parts[1]["level"] = 1
    assert (await client.post(f"{path}/import", headers=auth, json={"sections": parts})).status_code == 201


async def test_full_thesis_without_destination(client, auth):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type="thesis", target_word_count=100_000, thesis_profile={"approach": "Historical"})
    response = await client.post(f"{API}/projects", headers=auth, json=data)
    assert response.status_code == 201, response.text
    thesis = response.json()
    assert thesis["template"] == "thesis" and thesis["venue"] is None
    url = f"{API}/projects/{thesis['id']}"
    outline = await sections(client, thesis["id"], auth)
    keys = [s["key"] for s in outline]
    assert "findings" in keys and "experiments" not in keys and "architecture" not in keys
    assert sum(s["word_target"] or 0 for s in outline) == 100_000
    await client.patch(f"{API}/sections/{outline[0]['id']}", headers=auth, json={"word_target": 350})
    result = await client.patch(url, headers=auth, json={"target_word_count": 80_000})
    assert result.status_code == 200
    updated = await sections(client, thesis["id"], auth)
    assert updated[0]["word_target"] == 350
    assert next(s for s in updated if s["key"] == "findings")["word_target"] == 20_000
    result = await client.patch(url, headers=auth, json={"thesis_profile": {"degree": "PhD"}})
    assert result.status_code == 200
    profile = (await client.get(url, headers=auth)).json()["thesis_profile"]
    assert profile["degree"] == "PhD" and profile["approach"] == "Historical"
    for patch in ({"target_word_count": 100_001}, {"template": "ieee"}, {"paper_type": "journal"}):
        assert (await client.patch(url, headers=auth, json=patch)).status_code == 422
    for export in ({"format": "pdf", "template": "general"}, {"format": "docx", "template": "ieee"}):
        assert (await client.post(f"{url}/exports", headers=auth, json=export)).status_code == 422
    assert (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()["status"] == "ready"


async def test_paper_and_chapter_keep_separate_limits(client, auth):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    for kind in ("journal", "thesis_chapter"):
        data.update(paper_type=kind, target_word_count=30_000)
        paper = (await client.post(f"{API}/projects", headers=auth, json=data)).json()
        assert paper["template"] == "general" and not paper["thesis_profile"]
        for patch in ({"target_word_count": 30_001}, {"thesis_profile": {"degree": "PhD"}}, {"template": "thesis"}):
            assert (await client.post(f"{API}/projects", headers=auth, json={**data, **patch})).status_code == 422
            assert (await client.patch(f"{API}/projects/{paper['id']}", headers=auth, json=patch)).status_code == 422


async def test_thesis_subtree_move_review_and_export(client, auth, fake_llm):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    pid = (await client.post(f"{API}/projects", headers=auth, json={**data, "paper_type": "thesis"})).json()["id"]
    url = f"{API}/projects/{pid}"
    roots = {s["key"]: s["id"] for s in await sections(client, pid, auth)}

    async def add(parent, title):
        response = await client.post(f"{url}/sections", headers=auth, json={"title": title, "parent_id": parent})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    child = await add(roots["introduction"], "Collection")
    leaf = await add(child, "Archive")
    other = await add(roots["methodology"], "Selection")
    html = '<p>Manuscript evidence. <span data-cite="archive2020" class="citation">[1]</span></p>'
    edit = {"author_notes": "My notes", "word_target": 700, "content_html": html}
    saved = (await client.patch(f"{API}/sections/{leaf}", headers=auth, json=edit)).json()
    history_url = f"{API}/sections/{leaf}/versions"
    history = (await client.get(history_url, headers=auth)).json()
    assert history and 'data-cite="archive2020"' in saved["content_html"]
    before = await sections(client, pid, auth)
    assert next(s for s in before if s["id"] == leaf)["number"] == "1.1.1"
    ids = [s["id"] for s in before]
    ids.remove(child)
    ids.append(child)
    response = await client.post(f"{url}/sections/reorder", headers=auth, json={
        "section_ids": ids, "parents": {child: roots["methodology"]}})
    assert response.status_code == 200, response.text
    after = await sections(client, pid, auth)
    assert after == response.json()
    branch = [s for s in after if s["role"] == "methodology"]
    assert [s["id"] for s in branch] == [roots["methodology"], other, child, leaf]
    assert [s["number"] for s in branch] == ["3", "3.1", "3.2", "3.2.1"]
    for field in (*edit, "version", "parent_id"):
        assert branch[-1][field] == saved[field]
    assert (await client.get(history_url, headers=auth)).json() == history
    snapshot = await client.post(f"{API}/assessments/snapshots", headers=auth, json={"project_id": pid})
    assert snapshot.status_code == 201, snapshot.text
    text = snapshot.json()["text"]
    assert text.index("3.2 Collection") < text.index("3.2.1 Archive") < text.index("Manuscript evidence.")
    assert (await client.delete(f"{API}/sections/{child}", headers=auth)).status_code == 409
    preview = (await client.get(f"{url}/preview", headers=auth)).json()["content"]
    assert preview.index("### 3.2 Collection") < preview.index("#### 3.2.1 Archive")
    export = (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()
    file = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
    headings = {p.text: p.style.name for p in Document(io.BytesIO(file.content)).paragraphs}
    assert headings["3.2 Collection"] == "Heading 2" and headings["3.2.1 Archive"] == "Heading 3"
    await client.post(f"{url}/runs", headers=auth, json={"workflow": "review"})
    assert any(c.task == "qa_methodology" and "3.2.1 Archive" in c.messages[-1].content for c in fake_llm.calls)
    assert (await client.delete(url, headers=auth)).status_code == 204


async def test_section_tree_rejects_invalid_changes_atomically(client, auth, project):
    paper = await sections(client, project["id"], auth)
    payload = {"title": "Nested", "parent_id": paper[0]["id"]}
    response = await client.post(f"{API}/projects/{project['id']}/sections", headers=auth, json=payload)
    assert response.status_code == 422
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    pid = (await client.post(f"{API}/projects", headers=auth, json={**data, "paper_type": "thesis"})).json()["id"]
    url = f"{API}/projects/{pid}/sections"
    assert (await client.post(url, headers=auth, json=payload)).status_code == 422
    before = await sections(client, pid, auth)
    ids = [s["id"] for s in before]
    for parents in ({ids[1]: ids[1]}, {ids[1]: ids[2], ids[2]: ids[1]}, {ids[1]: paper[0]["id"]},
                    {ids[1]: ids[-1]}, {ids[0]: ids[1]}):
        response = await client.post(f"{url}/reorder", headers=auth, json={"section_ids": ids, "parents": parents})
        assert response.status_code == 422, response.text
    duplicate = await client.post(f"{url}/reorder", headers=auth, json={"section_ids": [*ids, ids[1]]})
    assert duplicate.status_code == 400
    assert await sections(client, pid, auth) == before


async def test_outsider_gets_404_and_viewer_cannot_edit(client, auth, project):
    pid = project["id"]
    outsider = hdr(await register(client, "outsider@example.org"))
    assert (await client.get(f"{API}/projects/{pid}", headers=outsider)).status_code == 404
    sec = (await sections(client, pid, auth))[2]
    assert (await client.get(f"{API}/sections/{sec['id']}", headers=outsider)).status_code == 404

    viewer = hdr(await register(client, "viewer@example.org"))
    r = await client.post(f"{API}/projects/{pid}/authors", headers=auth,
                          json={"name": "Viewer", "email": "viewer@example.org", "role": "viewer"})
    assert r.status_code == 201, r.text
    assert (await client.get(f"{API}/projects/{pid}", headers=viewer)).status_code == 200
    r = await client.patch(f"{API}/sections/{sec['id']}", headers=viewer, json={"content_html": "<p>x</p>"})
    assert r.status_code == 403
    assert (await client.delete(f"{API}/projects/{pid}", headers=viewer)).status_code in (403, 404)


async def test_section_edit_versions_conflict_restore(client, auth, project):
    sec = (await sections(client, project["id"], auth))[2]
    sid = sec["id"]
    r = await client.patch(f"{API}/sections/{sid}", headers=auth, json={
        "content_html": "<p>First draft<script>x</script></p>", "base_version": sec["version"]})
    assert r.status_code == 200, r.text
    v1 = r.json()
    assert "script" not in v1["content_html"] and v1["content_text"].startswith("First draft")
    assert v1["origin"] == "author"
    # Stale base_version -> conflict
    stale = await client.patch(f"{API}/sections/{sid}", headers=auth,
                               json={"content_html": "<p>Other</p>", "base_version": sec["version"]})
    assert stale.status_code == 409
    r = await client.patch(f"{API}/sections/{sid}", headers=auth,
                           json={"content_html": "<p>Second draft</p>", "base_version": v1["version"]})
    assert r.status_code == 200
    versions = (await client.get(f"{API}/sections/{sid}/versions", headers=auth)).json()
    assert len(versions) >= 2
    first = next(v for v in versions if v["version"] == v1["version"])
    r = await client.post(f"{API}/sections/{sid}/versions/{first['id']}/restore", headers=auth)
    assert r.status_code == 200 and "First draft" in r.json()["content_text"]


async def test_add_reorder_delete_sections(client, auth, project):
    pid = project["id"]
    r = await client.post(f"{API}/projects/{pid}/sections", headers=auth, json={"title": "Threats to Validity"})
    assert r.status_code == 201
    secs = await sections(client, pid, auth)
    ids = [s["id"] for s in secs][::-1]
    r = await client.post(f"{API}/projects/{pid}/sections/reorder", headers=auth, json={"section_ids": ids})
    assert r.status_code == 200 and [s["id"] for s in r.json()] == ids
    assert (await client.delete(f"{API}/sections/{ids[0]}", headers=auth)).status_code == 204
    assert len(await sections(client, pid, auth)) == len(ids) - 1


async def test_comments(client, auth, project):
    pid = project["id"]
    r = await client.post(f"{API}/projects/{pid}/comments", headers=auth, json={"body": "Check this"})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert len((await client.get(f"{API}/projects/{pid}/comments", headers=auth)).json()) == 1
    assert (await client.delete(f"{API}/comments/{cid}", headers=auth)).status_code == 204


async def test_delete_project(client, auth, project):
    assert (await client.delete(f"{API}/projects/{project['id']}", headers=auth)).status_code == 204
    assert (await client.get(f"{API}/projects/{project['id']}", headers=auth)).status_code == 404
