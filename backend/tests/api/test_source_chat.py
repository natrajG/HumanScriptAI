import io
import json
from uuid import UUID

from reportlab.pdfgen.canvas import Canvas

from app.core.config import settings
from app.models import ResearchSource
from app.services.embeddings import EmbeddingError
from app.services.llm.base import LLMError
from tests import conftest
from tests.conftest import PROJECT, hdr, register

API = "/api/v1"


async def test_paper_similarity_only_ranks_positive_included_project_matches(client, project, auth, db):
    pid = UUID(project["id"])
    other = UUID((await client.post(f"{API}/projects", json=PROJECT, headers=auth)).json()["id"])

    def paper(name, vector, owner=pid, included=True):
        embedding = vector + [0] * (settings.embedding_dim - 2) if vector else None
        src = ResearchSource(title=name, project_id=owner, provider="openalex", included=included,
                             citation_count=900, embedding=embedding)
        db.add(src)
        return src

    focus = paper("Focus", [1, 0])
    near = paper("Near", [4, 3])
    paper("Opposite", [-1, 0])
    paper("Zero", [0, 0])
    missing = paper("No embedding", None)
    excluded = paper("Excluded", [1, 0], included=False)
    foreign = paper("Foreign", [1, 0], owner=other)
    await db.commit()

    async def similar(src, headers=auth):
        return await client.get(f"{API}/projects/{pid}/sources/{src.id}/similar", headers=headers)

    assert (await similar(focus)).json() == [{"source_id": str(near.id), "similarity": 0.8}]
    assert (await similar(missing)).json() == []
    assert (await similar(excluded)).status_code == (await similar(foreign)).status_code == 422
    assert (await similar(focus, hdr(await register(client, "outside@example.org")))).status_code == 404
    for n in range(10):
        paper(str(n), [1, 0])
    await db.commit()
    cluster = (await similar(focus)).json()
    assert len(cluster) == 9 and all(edge["similarity"] == 1 for edge in cluster)


async def test_scoped_pdf_conversation_notes_and_brief(client, project, auth, fake_llm, monkeypatch):
    url = f"{API}/projects/{project['id']}"
    book = f"{url}/notebook"
    other = (await client.post(f"{API}/projects", json=PROJECT, headers=auth)).json()["id"]
    foreign = f"{API}/projects/{other}/notebook"
    files = {}
    for name in ("Alpha", "Beta", "Gamma", "Delta"):
        stream = io.BytesIO()
        pdf = Canvas(stream)
        for page in (1, 2):
            outcome = "decreased" if name == "Gamma" else "increased"
            pdf.drawString(50, 700, f"{name} regional survey page {page}: participation {outcome}.")
            pdf.showPage()
        pdf.save()
        upload = await client.post(f"{url}/documents", headers=auth,
                                   files={"file": (name + ".pdf", stream.getvalue(), "application/pdf")})
        files[upload.json()["id"]] = stream.getvalue()
    docs = (await client.get(f"{url}/documents", headers=auth)).json()
    selected = {d["source_id"] for d in docs if d["filename"] in ("Alpha.pdf", "Gamma.pdf")}
    assert len(selected) == 2
    focus = sorted(selected)[0]
    neighbours = (await client.get(f"{url}/sources/{focus}/similar", headers=auth)).json()
    assert {edge["source_id"] for edge in neighbours} == {d["source_id"] for d in docs} - {focus}
    selection = {"name": "Regional surveys", "source_ids": sorted(selected), "kind": "collection"}
    assert (await client.post(f"{foreign}/sets", headers=auth, json=selection)).status_code == 422
    assert (await client.post(f"{book}/sets", headers=auth, json={**selection, "source_ids": []})).status_code == 422
    assert (await client.post(f"{book}/sets", headers=auth, json=selection)).status_code == 201
    thread = (await client.post(f"{book}/sets", headers=auth, json={**selection, "kind": "thread"})).json()
    path = f"{book}/threads/{thread['id']}"
    assert (await client.get(f"{foreign}/threads/{thread['id']}", headers=auth)).status_code == 404

    def reply(task, req):
        assert task == "source_chat"
        payload = json.loads(req.messages[-1].content)
        assert "Beta" not in str(payload) and "Delta" not in str(payload)
        claims = [{"text": e["title"], "label": label, "quote": e["text"]}
                  for label, e in payload["evidence"].items()]
        return {"claims": claims}

    monkeypatch.setattr(conftest, "fake_json", reply)
    result = await client.post(path, headers=auth, json={"mode": "compare", "question": "Compare these surveys."})
    assert result.status_code == 201, result.text
    message = result.json()
    anchors = [c["evidence"] for c in message["claims"]]
    assert {a["source_id"] for a in anchors} == selected and {a["page"] for a in anchors} == {1, 2}
    for a in anchors:
        assert f"page {a['page']}" in a["text"] and a["index"] == a["page"] - 1
        assert ("decreased" if "Gamma" in a["text"] else "increased") in a["text"]
    doc = anchors[0]["document_id"]
    assert (await client.get(f"{book}/pdf/{doc}", headers=auth)).content == files[doc]
    assert (await client.get(f"{foreign}/pdf/{doc}", headers=auth)).status_code == 404

    async def offline(*args, **kwargs):
        raise EmbeddingError("offline")

    monkeypatch.setattr("app.services.embeddings.embed_texts", offline)
    follow = await client.post(path, headers=auth, json={"question": "What do they share?"})
    assert {c["evidence"]["source_id"] for c in follow.json()["claims"]} == selected
    assert "Compare these surveys." in fake_llm.calls[-1].messages[-1].content
    assert len((await client.get(path, headers=auth)).json()) == 2
    note_id = message["id"]
    assert (await client.post(f"{foreign}/notes/{note_id}", headers=auth)).status_code == 404
    for _ in range(2):
        assert (await client.post(f"{book}/notes/{note_id}", headers=auth)).status_code == 200
    saved = (await client.get(book, headers=auth)).json()
    assert len(saved["sets"]) == 2 and len(saved["notes"]) == 1
    assert saved["notes"][0]["claims"] == message["claims"]
    intro = {"mode": "introduction", "note_ids": [note_id]}
    assert (await client.post(path, headers=auth, json=intro)).json()["note_ids"] == [note_id]
    assert not json.loads(fake_llm.calls[-1].messages[-1].content)["history"]
    narrow = await client.post(f"{book}/sets", headers=auth, json={
        **selection, "kind": "thread", "source_ids": [next(iter(selected))]})
    assert (await client.post(f"{book}/threads/{narrow.json()['id']}", headers=auth, json=intro)).status_code == 422
    section = (await client.get(f"{url}/sections", headers=auth)).json()[2]["id"]
    sec_url = f"{API}/sections/{section}"
    await client.patch(sec_url, headers=auth, json={"author_notes": "Existing.", "content_html": "<p>Keep.</p>"})
    for _ in range(2):
        res = await client.post(f"{book}/brief", headers=auth, json={"section_id": section, "note_ids": [note_id]})
        assert res.status_code == 204
    updated = (await client.get(sec_url, headers=auth)).json()
    assert updated["content_html"] == "<p>Keep.</p>" and updated["author_notes"].startswith("Existing.")
    assert updated["author_notes"].count(note_id) == 1 and "p. 2" in updated["author_notes"]
    viewer = hdr(await register(client, "reader@example.org"))
    await client.post(f"{url}/authors", headers=auth,
                      json={"name": "Reader", "email": "reader@example.org", "role": "viewer"})
    assert (await client.post(path, headers=viewer, json={"mode": "summary"})).status_code == 403
    await client.patch(f"{API}/sources/{next(iter(selected))}", headers=auth, json={"included": False})
    assert (await client.post(path, headers=auth, json={"mode": "summary"})).status_code == 422
    assert len(fake_llm.calls) == 3


async def test_chat_abstains_without_evidence_or_with_invalid_attribution(client, project, auth, fake_llm, monkeypatch):
    url = f"{API}/projects/{project['id']}"
    for abstract in (None, "Actual study evidence."):
        src = (await client.post(f"{url}/sources", headers=auth, json={
            "provider": "crossref", "title": "A survey", "abstract": abstract})).json()
        thread = (await client.post(f"{url}/notebook/sets", headers=auth, json={
            "kind": "thread", "name": "Test", "source_ids": [src["id"]]})).json()
        path = f"{url}/notebook/threads/{thread['id']}"
        for label, quote in (("E99", "Actual study evidence."), ("E1", "Invented quotation.")):
            monkeypatch.setattr(conftest, "fake_json", lambda task, req, lab=label, q=quote: {
                "claims": [{"text": "Unsupported", "label": lab, "quote": q}]})
            msg = (await client.post(path, headers=auth, json={"mode": "summary"})).json()
            assert not msg["claims"]
            assert (await client.post(f"{url}/notebook/notes/{msg['id']}", headers=auth)).status_code == 422
    assert len(fake_llm.calls) == 2

    async def unavailable(*args, **kwargs):
        raise LLMError("offline")

    monkeypatch.setattr("app.agents.runtime.complete_json", unavailable)
    failure = await client.post(path, headers=auth, json={"mode": "argument"})
    assert failure.status_code == 503
    assert len((await client.get(path, headers=auth)).json()) == 2
