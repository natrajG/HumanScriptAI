import json

from tests.conftest import PROJECT

API = "/api/v1"


async def setup_section(client, auth, project, key="introduction"):
    pid = project["id"]
    r = await client.post(f"{API}/projects/{pid}/runs", headers=auth,
                          json={"workflow": "discovery", "params": {"providers": ["crossref", "openalex"]}})
    assert r.status_code == 202
    secs = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()
    return next(s for s in secs if s["key"] == key)


def parse_sse(raw: str) -> list[tuple[str, object]]:
    events, ev = [], None
    for line in raw.splitlines():
        if line.startswith("event:"):
            ev = line[6:].strip()
        elif line.startswith("data:") and ev:
            events.append((ev, json.loads(line[5:].strip())))
            ev = None
    return events


async def test_stream_generate_proposal_then_accept(client, auth, project):
    sec = await setup_section(client, auth, project)
    async with client.stream("POST", f"{API}/sections/{sec['id']}/ai/stream", headers=auth,
                             json={"action": "generate"}) as r:
        assert r.status_code == 200
        raw = "".join([chunk async for chunk in r.aiter_text()])
    events = parse_sse(raw)
    kinds = [e for e, _ in events]
    assert "token" in kinds and kinds[-1] == "proposal", kinds
    proposal = events[-1][1]
    # [S1] labels are mapped to real reference keys; no invented sources.
    assert proposal["cited_keys"] and not proposal["invalid_citation_labels"]
    assert 'data-cite="' in proposal["html"]
    assert proposal["quality"]["scores"]

    # Proposal is not saved until the author accepts it.
    cur = (await client.get(f"{API}/sections/{sec['id']}", headers=auth)).json()
    assert cur["content_text"] == ""
    r = await client.patch(f"{API}/sections/{sec['id']}", headers=auth, json={
        "content_html": proposal["html"], "base_version": cur["version"], "change_source": "ai_generate",
        "ai_log_id": proposal["ai_log_id"]})
    assert r.status_code == 200, r.text
    assert r.json()["origin"] == "ai_drafted"

    refs = (await client.get(f"{API}/projects/{project['id']}/references", headers=auth)).json()
    assert {x["cite_key"] for x in refs} >= set(proposal["cited_keys"])
    assert all(x["cited_count"] >= 1 for x in refs if x["cite_key"] in proposal["cited_keys"])
    ev = (await client.get(f"{API}/projects/{project['id']}/evidence", headers=auth)).json()
    assert ev and all(e["source_passage"] for e in ev)  # every claim is traceable to a passage

    logs = (await client.get(f"{API}/projects/{project['id']}/ai-logs", headers=auth)).json()
    log = next(x for x in logs if x["id"] == proposal["ai_log_id"])
    assert log["author_decision"] == "accepted" and log["provider"] == "ollama"


async def test_write_actions_and_reviews(client, auth, project):
    sec = await setup_section(client, auth, project, "related_work")
    r = await client.post(f"{API}/sections/{sec['id']}/ai/write", headers=auth, json={"action": "generate"})
    assert r.status_code == 200, r.text
    prop = r.json()
    r = await client.patch(f"{API}/sections/{sec['id']}", headers=auth,
                           json={"content_html": prop["html"], "change_source": "ai_generate",
                                 "ai_log_id": prop["ai_log_id"]})
    assert r.status_code == 200
    r = await client.post(f"{API}/sections/{sec['id']}/ai/write", headers=auth,
                          json={"action": "expand", "selection": "However, the faithfulness of citations."})
    assert r.status_code == 200
    rej = await client.post(f"{API}/ai-logs/{r.json()['ai_log_id']}/decision", headers=auth,
                            json={"decision": "rejected"})
    assert rej.status_code == 200 and rej.json()["author_decision"] == "rejected"

    tr = await client.post(f"{API}/sections/{sec['id']}/ai/technical-review", headers=auth)
    assert tr.status_code == 200 and "issues" in tr.json()
    cs = await client.post(f"{API}/sections/{sec['id']}/ai/citation-suggestions", headers=auth)
    assert cs.status_code == 200 and "suggestions" in cs.json()
    rv = await client.post(f"{API}/sections/{sec['id']}/review", headers=auth)
    assert rv.status_code == 200 and rv.json()["scores"]


async def test_empty_section_review_rejected(client, auth, project):
    secs = (await client.get(f"{API}/projects/{project['id']}/sections", headers=auth)).json()
    r = await client.post(f"{API}/sections/{secs[2]['id']}/ai/technical-review", headers=auth)
    assert r.status_code == 400


async def test_guided_drafting_requires_author_inputs_and_flags_missing_support(client, auth, fake_llm):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type="thesis", research_questions=["How did the archive change?"])
    pid = (await client.post(f"{API}/projects", headers=auth, json=data)).json()["id"]
    url = f"{API}/projects/{pid}/sections"
    roots = (await client.get(url, headers=auth)).json()
    child = (await client.post(url, headers=auth, json={"parent_id": roots[1]["id"], "title": "Context"})).json()
    section = f"{API}/sections/{child['id']}"
    path = f"{section}/ai/write"
    for action in ("structure_notes", "takeaways"):
        assert (await client.post(path, headers=auth, json={"action": action})).status_code == 400
    assert (await client.post(path, headers=auth, json={"action": "survey_questions"})).status_code == 422
    assert not fake_llm.calls
    response = await client.post(path, headers=auth, json={"action": "survey_questions", "survey_relevant": True})
    assert response.status_code == 200
    survey = next(c for c in fake_llm.calls if c.task == "section_survey_questions")
    assert "neutral survey questions" in survey.messages[-1].content
    for action, placeholder in (("conclusion", "[AUTHOR INPUT NEEDED: results or supported argument]"),
                                ("literature_review", "[CITATION NEEDED]")):
        result = await client.post(path, headers=auth, json={"action": action})
        assert placeholder in result.json()["placeholders"]
    await client.patch(section, headers=auth, json={"author_notes": "Compare the two registers."})
    response = await client.post(f"{section}/ai/stream", headers=auth, json={"action": "structure_notes"})
    event, proposal = parse_sse(response.text)[-1]
    assert event == "proposal" and proposal["action"] == "structure_notes" and proposal["ai_log_id"]
    prompt = next(c.messages[-1].content for c in fake_llm.calls if c.task == "section_structure_notes")
    assert "1 Introduction > 1.1 Context" in prompt and "Compare the two registers" in prompt
    assert "How did the archive change?" in prompt
    assert not (await client.get(section, headers=auth)).json()["content_html"]
    original = (await client.patch(section, headers=auth, json={"content_html": "<p>Author text.</p>"})).json()
    draft = (await client.post(path, headers=auth, json={"action": "paragraph"})).json()
    accepted = await client.patch(section, headers=auth, json={
        "content_html": original["content_html"] + draft["html"], "change_source": "ai_edit",
        "base_version": original["version"], "ai_log_id": draft["ai_log_id"],
    })
    assert accepted.json()["origin"] == "mixed"
    versions = (await client.get(f"{section}/versions", headers=auth)).json()
    assert versions[0]["ai_log_id"] == draft["ai_log_id"]
    logs = (await client.get(f"{API}/projects/{pid}/ai-logs", headers=auth)).json()
    entry = next(log for log in logs if log["id"] == draft["ai_log_id"])
    assert entry["contribution_type"] == "drafted" and entry["author_decision"] == "accepted"
    report = (await client.get(f"{API}/projects/{pid}/transparency", headers=auth)).json()
    disclosure = report["suggested_disclosure"]
    assert "accepted or modified in: Context." in disclosure
    assert "approved by the authors" not in disclosure and "references were checked" not in disclosure


async def test_guided_draft_reuses_selected_markers_but_not_invented_keys(client, auth, project, monkeypatch):
    from tests import conftest

    sec = await setup_section(client, auth, project)
    monkeypatch.setattr(conftest, "fake_text", lambda _: "A result [@kept]. A study [S1]. Fiction [@invented].")
    response = await client.post(f"{API}/sections/{sec['id']}/ai/write", headers=auth, json={
        "action": "paragraph", "selection": "A result [@kept]."})
    assert response.status_code == 200, response.text
    result = response.json()
    assert 'data-cite="kept"' in result["html"] and result["cited_keys"]
    assert "invented" not in result["html"] and result["invalid_citation_labels"] == ["[@invented]"]
    assert "[CITATION NEEDED]" in result["placeholders"]


async def test_refiner_retains_project_terminology_and_qualifiers(client, auth, project, monkeypatch):
    from tests import conftest

    await client.patch(f"{API}/projects/{project['id']}", headers=auth,
                       json={"voice_profile": {"preferred_terms": ["oral histories"]}})
    source = "The oral histories may describe the original settlement [@survey]."
    for changed in (source.replace("oral histories", "accounts"), source.replace("may ", ""),
                    source.replace("[@survey]", "")):
        monkeypatch.setattr(conftest, "fake_text", lambda _, text=changed: text)
        response = await client.post(f"{API}/ai/refine", headers=auth, json={
            "project_id": project["id"], "text": source, "goals": ["clarity", "terminology"]})
        out = response.json()
        assert out["retained"] and out["revised"] == source and out["warnings"]


async def test_refine_preserves_numbers_and_reports_metrics(client, auth, project):
    text = ("The proposed approach is very effective and it achieves 91.2% accuracy [1]. "
            "The approach is very simple. The approach is very fast.")
    r = await client.post(f"{API}/ai/refine", headers=auth,
                          json={"text": text, "project_id": project["id"], "goals": ["clarity", "concision"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert "very" not in out["revised"] and "91.2" in out["revised"]
    assert out["warnings"] == []
    assert out["diff"] and out["before"]["scores"] and out["after"]["scores"]


async def test_quality_analyze_is_deterministic(client, auth):
    body = {"text": "Retrieval improves grounding [1]. However, evaluation remains limited. " * 5}
    a = (await client.post(f"{API}/quality/analyze", headers=auth, json=body)).json()
    b = (await client.post(f"{API}/quality/analyze", headers=auth, json=body)).json()
    assert a == b and a["criteria"]


async def test_refiner_rejects_false_assignment_without_changing_project(client, auth, project, monkeypatch):
    from tests import conftest

    url = f"{API}/projects/{project['id']}/sections"
    before = (await client.get(url, headers=auth)).json()
    source = "Group A gained 5 mg [1]. Group B gained 3 mg [2]."
    monkeypatch.setattr(conftest, "fake_text", lambda _: "Group B gained 5 mg [1]. Group A gained 3 mg [2].")
    result = await client.post(f"{API}/ai/refine", headers=auth, json={"text": source, "project_id": project["id"]})
    out = result.json()
    assert out["retained"] and out["revised"] == source and out["warnings"]
    assert out["assessment"]["evidence_issues"] and out["ai_log_id"]
    assert all(op["op"] == "equal" for op in out["diff"])
    decision = await client.post(f"{API}/ai-logs/{out['ai_log_id']}/decision", headers=auth,
                                 json={"decision": "rejected"})
    assert decision.status_code == 200
    assert (await client.get(url, headers=auth)).json() == before


async def test_project_proposal_precedes_language_edit(client, auth, project, fake_llm):
    section = await setup_section(client, auth, project)
    source = "It is important to note that the lecture was very short."
    result = await client.post(f"{API}/ai/refine", headers=auth,
                               json={"text": source, "project_id": project["id"], "goals": ["flow"]})
    out = result.json()
    assert out["assessment"]["structure"]["proposal"] == "The lecture was very short."
    assert "The lecture was very short." in fake_llm.calls[-1].messages[-1].content
    assert out["revised"] == "The lecture was short." and not out["retained"]
    assert out["diff"] and out["before"] and out["after"]
    url = f"{API}/sections/{section['id']}"
    current = (await client.get(url, headers=auth)).json()
    assert not current["content_text"]
    accepted = await client.patch(url, headers=auth, json={
        "content_html": f"<p>{out['revised']}</p>", "base_version": current["version"],
        "change_source": "ai_edit", "ai_log_id": out["ai_log_id"],
    })
    assert accepted.status_code == 200
    saved = (await client.get(url, headers=auth)).json()
    assert saved["content_text"] == out["revised"] and saved["version"] > current["version"]
