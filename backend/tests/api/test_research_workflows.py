import io
import json

import httpx
from docx import Document

from app.core.config import settings
from app.services.academic.search import default_providers_for, fetch_by_doi, search_openalex
from tests import conftest
from tests.conftest import DOI_A, DOI_B, PROJECT, hdr, register

API = "/api/v1"


async def run(client, auth, pid, workflow, **params):
    r = await client.post(f"{API}/projects/{pid}/runs", headers=auth, json={"workflow": workflow, "params": params})
    assert r.status_code == 202, r.text
    out = (await client.get(f"{API}/runs/{r.json()['id']}", headers=auth)).json()
    assert out["status"] == "succeeded", out
    return out


async def test_search_returns_real_metadata_shapes(client, auth, project):
    r = await client.post(f"{API}/projects/{project['id']}/search", headers=auth,
                          json={"query": "retrieval augmented generation", "providers": ["crossref", "openalex"]})
    assert r.status_code == 200, r.text
    results = r.json()["records"]
    assert not r.json()["errors"]
    dois = {x["doi"] for x in results}
    assert DOI_A in dois and DOI_B in dois
    assert all(x["title"] for x in results)


async def test_openalex_key_scoped_to_search_and_doi_fallback(http_mock, monkeypatch):
    monkeypatch.setattr(settings, "openalex_api_key", "test-openalex")
    monkeypatch.setattr(settings, "semantic_scholar_api_key", None)
    assert "semantic_scholar" not in default_providers_for("History")
    assert (await search_openalex("retrieval"))[0].doi == DOI_B
    assert (await fetch_by_doi(DOI_B)).doi == DOI_B
    requests = [call.request for call in http_mock.calls]
    assert [r.url.host for r in requests] == ["api.openalex.org", "api.crossref.org", "api.openalex.org"]
    for request in requests:
        assert "test-openalex" not in str(request.url)
        expected = "Bearer test-openalex" if request.url.host == "api.openalex.org" else None
        assert request.headers.get("Authorization") == expected

    monkeypatch.setattr(settings, "openalex_api_key", "")
    monkeypatch.setattr(settings, "semantic_scholar_api_key", "test-semantic")
    assert "semantic_scholar" in default_providers_for("History")
    await search_openalex("retrieval")
    assert "Authorization" not in http_mock.calls[-1].request.headers


async def test_semantic_scholar_key_and_rate_limit(client, auth, project, http_mock, monkeypatch):
    monkeypatch.setattr(settings, "semantic_scholar_api_key", "test-semantic")
    endpoint = "https://api.semanticscholar.org/graph/v1/paper/search"
    http_mock.get(endpoint).mock(return_value=httpx.Response(429))
    response = await client.post(f"{API}/projects/{project['id']}/search", headers=auth, json={
        "query": "urban tree canopy", "providers": ["semantic_scholar", "openalex"],
    })
    assert response.status_code == 200
    data = response.json()
    assert "semantic_scholar" in data["errors"]
    assert [record["doi"] for record in data["records"]] == [DOI_B]
    assert "test-semantic" not in response.text
    requests = {call.request.url.host: call.request for call in http_mock.calls}
    assert requests["api.semanticscholar.org"].headers["x-api-key"] == "test-semantic"
    assert "x-api-key" not in requests["api.openalex.org"].headers
    assert all("test-semantic" not in str(request.url) for request in requests.values())


async def test_provider_date_parameters_and_normalized_year_check(client, auth, project, http_mock):
    result = (await client.post(f"{API}/projects/{project['id']}/search", headers=auth, json={
        "query": "retrieval", "year_from": 2022, "year_to": 2022,
        "providers": ["openalex", "semantic_scholar", "arxiv", "pubmed"]})).json()
    assert not result["errors"]
    assert [r["doi"] for r in result["records"]] == [DOI_B]
    params = {call.request.url.host: call.request.url.params for call in http_mock.calls}
    assert params["api.openalex.org"]["filter"] == "from_publication_date:2022-01-01,to_publication_date:2022-12-31"
    assert params["api.semanticscholar.org"]["year"] == "2022-2022"
    assert "submittedDate:[202201010000 TO 202212312359]" in params["export.arxiv.org"]["search_query"]
    assert "2022:2022[dp]" in params["eutils.ncbi.nlm.nih.gov"]["term"]


async def test_search_bounds_provider_filters_cache_and_discovery_scope(client, auth, project, http_mock, fake_llm):
    pid = project["id"]
    url = f"{API}/projects/{pid}"
    crossref = http_mock.get("https://api.crossref.org/works").mock(return_value=httpx.Response(
        200, json={"message": {"items": [
            conftest.crossref_item(), conftest.crossref_item(doi="10.1234/old", title="Older work", year=1998),
            {**conftest.crossref_item(doi="10.1234/missing", title="No date"), "issued": {}},
        ]}}))
    scope = {"providers": ["crossref"], "year_from": 2023, "year_to": 2023}
    for params in ({"providers": []}, {"providers": ["unknown"]}, {"year_from": 2023, "year_to": 2022},
                   {"library_only": True, "providers": ["crossref"]}):
        assert (await client.post(f"{url}/search", headers=auth, json={"query": "RAG", **params})).status_code == 422
        invalid = await client.post(f"{url}/runs", headers=auth, json={"workflow": "discovery", "params": params})
        assert invalid.status_code == 422
    for start, titles in [(1998, 2), (2023, 1), (2023, 1)]:
        response = await client.post(f"{url}/search", headers=auth, json={"query": "RAG", **scope, "year_from": start})
        assert len(response.json()["records"]) == titles
        assert [r["title"] for r in response.json()["undated"]] == ["No date"]
    assert crossref.call_count == 2
    assert crossref.calls.last.request.url.params["filter"] == "from-pub-date:2023-01-01,until-pub-date:2023-12-31"
    await run(client, auth, pid, "discovery", queries=["survey"], providers=["openalex"])
    http_mock.get("https://api.openalex.org/works").mock(return_value=httpx.Response(503))
    result = (await run(client, auth, pid, "discovery", queries=["RAG"], **{
        **scope, "providers": ["openalex", "crossref"]}))["result"]
    assert result["records_found"] == result["undated_count"] == 1
    assert result["searches"][0]["counts"]["crossref"] == {"matched": 1, "returned": 3, "undated": 1}
    assert "openalex" in result["search_errors"]
    library = (await client.get(f"{url}/sources", headers=auth)).json()
    assert {s["doi"] for s in library} == {DOI_A, DOI_B}
    wanted = next(s["id"] for s in library if s["doi"] == DOI_A)
    assert result["source_ids"] == result["synthesis_source_ids"] == [wanted]
    matrix = (await client.get(f"{url}/literature", headers=auth)).json()
    assert [s["source_id"] for s in matrix["rows"]] == [wanted]
    prompt = [c for c in fake_llm.calls if c.task == "synthesize_literature"][-1].messages[-1].content
    assert "Retrieval-Augmented Generation" in prompt and "A Survey of Hallucination" not in prompt
    failure = await client.post(f"{url}/runs", headers=auth, json={
        "workflow": "discovery", "params": {"providers": ["openalex"], "queries": ["outage"]}})
    failed = (await client.get(f"{API}/runs/{failure.json()['id']}", headers=auth)).json()
    assert failed["status"] == "failed" and "openalex" in failed["result"]["search_errors"]
    assert (await client.get(f"{url}/literature", headers=auth)).json() == matrix


async def test_library_only_search_and_discovery_never_expand_scope(client, auth, project, fake_llm, http_mock):
    pid = project["id"]
    url = f"{API}/projects/{pid}"
    other = (await client.post(f"{API}/projects", headers=auth, json=PROJECT)).json()["id"]
    ids = {}
    for title, year in [("Archive record", 2020), ("Archive unknown", None), ("Archive old", 2019),
                        ("Different subject", 2020), ("Archive excluded", 2020), ("Archive other", 2020)]:
        target = other if title == "Archive other" else pid
        source = await client.post(f"{API}/projects/{target}/sources", headers=auth, json={
            "provider": "upload", "title": title, "year": year, "abstract": f"Abstract of {title}."})
        ids[title] = source.json()["id"]
    await client.patch(f"{API}/sources/{ids['Archive excluded']}", headers=auth, json={"included": False})
    scope = {"library_only": True, "year_from": 2020}
    search = (await client.post(f"{url}/search", headers=auth, json={"query": "archive", **scope})).json()
    assert [r["source_id"] for r in search["records"]] == [ids["Archive record"]]
    assert [r["title"] for r in search["undated"]] == ["Archive unknown"]
    result = (await run(client, auth, pid, "discovery", queries=["archive"], **scope))["result"]
    assert result["source_ids"] == result["analyzed_source_ids"] == result["synthesis_source_ids"] == [
        ids["Archive record"]]
    assert result["undated_count"] == 1 and not result["providers"] and not result["new_sources"]
    empty = (await run(client, auth, pid, "discovery", library_only=True, year_to=1900))["result"]
    assert not empty["source_ids"] and not empty["synthesis_source_ids"]
    assert [c.task for c in fake_llm.calls] == ["analyze_sources", "synthesize_literature"]
    assert not any(call.request.method == "GET" and call.request.url.host != "ollama.test" for call in http_mock.calls)


async def test_discovery_outline_review_pipeline(client, auth, project, fake_llm):
    pid = project["id"]
    out = await run(client, auth, pid, "discovery", providers=["crossref", "openalex", "semantic_scholar"])
    assert out["result"]["new_sources"] >= 2  # crossref + semantic scholar duplicates merged by DOI
    assert out["result"]["analyzed"] >= 1
    assert any(p["step"] == "search" for p in out["progress"])

    sources = (await client.get(f"{API}/projects/{pid}/sources", headers=auth)).json()
    assert len({s["doi"] for s in sources}) == len(sources), "sources must be deduplicated by DOI"
    lit = (await client.get(f"{API}/projects/{pid}/literature", headers=auth)).json()
    assert lit["rows"] and lit["gaps"]
    gap = lit["gaps"][0]
    assert "hypothesis" in gap  # gaps are labelled as hypotheses for author validation
    r = await client.patch(f"{API}/projects/{pid}/gaps/0", headers=auth, json={"status": "accepted"})
    assert r.status_code == 200, r.text

    await run(client, auth, pid, "outline")
    secs = (await client.get(f"{API}/projects/{pid}/sections", headers=auth)).json()
    intro = next(s for s in secs if s["key"] == "introduction")
    assert intro["guidance"] and "Motivation" in intro["guidance"]

    # Review workflow produces explicit criterion-based scores.
    await client.patch(f"{API}/sections/{intro['id']}", headers=auth, json={
        "content_html": "<p>Retrieval-augmented generation grounds outputs in documents. However, citation "
                        "faithfulness remains insufficiently measured in current evaluations.</p>"})
    rv = await run(client, auth, pid, "review")
    scores = rv["result"]["scores"]
    for k in ("writing_quality", "methodology_quality", "citation_accuracy", "formatting_compliance"):
        assert k in scores, scores
    review = (await client.get(f"{API}/reviews/{rv['result']['review_id']}", headers=auth)).json()
    assert review["issues"] and review["metrics"]
    tasks = {c.task for c in fake_llm.calls}
    assert {"plan_queries", "analyze_sources", "synthesize_literature", "build_outline"} <= tasks


async def test_evidence_decisions_question_adoption_and_selective_guidance(client, auth, fake_llm, monkeypatch):
    original = conftest.fake_json

    def synthesize(task, req):
        if task != "synthesize_literature":
            return original(task, req)
        return {
            "background": [{"statement": "Retrieval is studied.", "sources": ["S1"]},
                           {"statement": "Unresolved", "sources": ["S1", "S99"]}],
            "disagreements": [{"comparison": "Different outcomes", "sources": ["S1", "S2"]},
                              {"comparison": "One source twice", "sources": ["S1", "S1"]}],
            "gaps": [{"hypothesis": "Limited comparison", "category": "Evaluation", "question": "Which metric?",
                      "supporting_sources": ["S1"], "status": "accepted", "author_validated": True},
                     {"hypothesis": "Rejected direction", "question": "Why?", "supporting_sources": ["S2"]},
                     {"hypothesis": "Untraceable", "supporting_sources": ["S99"]}],
        }

    monkeypatch.setattr(conftest, "fake_json", synthesize)
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type="thesis", research_questions=["Original question?"])
    pid = (await client.post(f"{API}/projects", headers=auth, json=data)).json()["id"]
    url = f"{API}/projects/{pid}"
    result = await run(client, auth, pid, "discovery", queries=["Retrieval"], providers=["openalex", "crossref"])
    ids = result["result"]["synthesis_source_ids"]
    lit = (await client.get(f"{url}/literature", headers=auth)).json()
    assert lit["matrix"]["background"] == [{"statement": "Retrieval is studied.", "sources": [ids[0]]}]
    assert lit["matrix"]["disagreements"] == [{"comparison": "Different outcomes", "sources": ids}]
    assert all(r["abstract"] and r["analysis_basis"] == "abstract" for r in lit["rows"])
    gap, rejected = lit["gaps"]
    assert gap["status"] == "hypothesis" and not gap["author_validated"]
    assert gap["category"] == "Evaluation" and gap["question"] == "Which metric?"
    wrong = await client.patch(f"{url}/gaps/0", headers=auth, json={"status": "accepted", "gap_id": rejected["id"]})
    assert wrong.status_code == 409
    for index, status in enumerate(("accepted", "rejected")):
        decision = await client.patch(f"{url}/gaps/{index}", headers=auth, json={
            "status": status, "gap_id": lit["gaps"][index]["id"], "notes": "Checked by author"})
        assert decision.json()["author_validated"] == (status == "accepted")
    project = (await client.get(url, headers=auth)).json()
    assert project["research_questions"] == data["research_questions"]
    edited = "How does metric choice affect citation evaluation?"
    changes = {"plan_base": project["updated_at"], "research_questions": ["Original question?", edited],
               "question_adoptions": {rejected["id"]: edited}}
    assert (await client.patch(url, headers=auth, json=changes)).status_code == 409
    changes["question_adoptions"] = {gap["id"]: edited}
    saved = await client.patch(url, headers=auth, json=changes)
    assert saved.status_code == 200, saved.text
    assert saved.json()["research_questions"] == changes["research_questions"]
    assert (await client.patch(url, headers=auth, json=changes)).status_code == 409
    await run(client, auth, pid, "discovery", library_only=True)
    again = (await client.get(f"{url}/literature", headers=auth)).json()
    assert [g["status"] for g in again["gaps"]] == ["accepted", "rejected"]
    assert again["gaps"][0]["adopted_question"] == edited and again["gaps"][1]["notes"] == "Checked by author"
    sections = (await client.get(f"{url}/sections", headers=auth)).json()
    intro = next(s for s in sections if s["key"] == "introduction")
    path = f"{API}/sections/{intro['id']}"
    await client.patch(path, headers=auth, json={"guidance": "Keep this.", "content_html": "<p>Author text.</p>"})
    outline = await run(client, auth, pid, "outline")
    prompt = next(c.messages[-1].content for c in fake_llm.calls if c.task == "build_outline")
    assert f"Linked author question: {edited}" in prompt and "Rejected direction" not in prompt
    proposal = outline["result"]["proposal"]
    assert next(e for e in proposal["existing"] if e["key"] == "introduction")["append"]
    assert (await client.get(path, headers=auth)).json()["guidance"] == "Keep this."
    applied = await client.post(f"{url}/outline/{outline['id']}/apply", headers=auth,
                                json={"guidance_keys": ["introduction"]})
    assert applied.status_code == 204, applied.text
    updated = (await client.get(path, headers=auth)).json()
    assert updated["guidance"] == f"Keep this.\nResearch question: {edited}"
    assert updated["content_html"] == "<p>Author text.</p>"
    pending = await run(client, auth, pid, "outline")
    assert not next(e for e in pending["result"]["proposal"]["existing"] if e["key"] == "introduction")["guidance"]
    await client.patch(f"{API}/sources/{ids[0]}", headers=auth, json={"included": False})
    stale = await client.post(f"{url}/outline/{pending['id']}/apply", headers=auth,
                              json={"guidance_keys": ["methodology"]})
    assert stale.status_code == 409 and "evidence changed" in stale.text
    reduced = (await client.get(f"{url}/literature", headers=auth)).json()
    assert not reduced["matrix"]["background"] and not reduced["matrix"]["disagreements"]
    assert not reduced["gaps"][0]["available"]
    await run(client, auth, pid, "discovery", library_only=True)
    changed = (await client.get(f"{url}/literature", headers=auth)).json()
    assert changed["gaps"][0]["status"] == "hypothesis"
    assert {g["status"] for g in changed["matrix"]["prior_decisions"]} == {"accepted", "rejected"}
    await client.patch(f"{API}/sources/{ids[0]}", headers=auth, json={"included": True})
    await run(client, auth, pid, "discovery", library_only=True)
    restored = (await client.get(f"{url}/literature", headers=auth)).json()
    assert restored["gaps"] == again["gaps"]


async def test_long_review_checkpoints_anchors_and_staleness(client, auth, fake_llm, monkeypatch):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type="thesis", research_questions=["How many participants?"])
    pid = (await client.post(f"{API}/projects", json=data, headers=auth)).json()["id"]
    url = f"{API}/projects/{pid}"
    sections = (await client.get(f"{url}/sections", headers=auth)).json()
    ids = {s["key"]: s["id"] for s in sections}
    texts = {"introduction": "We enrolled 42 participants.",
             "methodology": " ".join(f"observation{i}" for i in range(16000)),
             "conclusion": "All 39 participants completed the study."}
    for key, text in texts.items():
        response = await client.patch(f"{API}/sections/{ids[key]}", headers=auth,
                                      json={"content_html": f"<p>{text}</p>"})
        assert response.status_code == 200, response.text

    calls = []
    interrupt = True
    invalid = True

    def review(task, req):
        nonlocal interrupt, invalid
        payload = json.loads(req.messages[-1].content)
        assert payload["questions"] == data["research_questions"]
        if task == "coverage_batch":
            text = payload["text"]
            calls.append(text)
            if len(calls) == 2 and interrupt:
                interrupt = False
                raise RuntimeError("Worker interrupted")
            if text == texts["conclusion"] and invalid:
                invalid = False
                return {"quotes": ["This quote does not exist."], "findings": []}
            return {"quotes": [text[:60]], "findings": []}
        assert task == "coverage_compare"
        quotes = [a["quote"] for a in payload["excerpts"]]
        findings = []
        if texts["introduction"] in quotes and texts["conclusion"] in quotes:
            findings.append({"category": "claims", "message": "Check the sample sizes.",
                             "suggestion": "Explain attrition.", "anchors": [0, len(quotes) - 1]})
        return {"retain": [0], "findings": findings}

    monkeypatch.setattr(conftest, "fake_json", review)
    params = {"mode": "coverage"}
    started = await client.post(f"{url}/runs", headers=auth, json={"workflow": "review", "params": params})
    stopped = (await client.get(f"{API}/runs/{started.json()['id']}", headers=auth)).json()
    assert stopped["status"] == "failed" and "interrupted" in stopped["error"]
    first = stopped["result"]["review_id"]
    interrupted = (await client.get(f"{API}/reviews/{first}", headers=auth)).json()
    assert interrupted["metrics"]["status"] == "interrupted"
    partial = await run(client, auth, pid, "review", mode="coverage", retry_id=first)
    assert partial["result"]["failed_batches"] == 1 and partial["result"]["coverage"] == "partial"
    assert partial["attempts"] > 1
    partial_id = partial["result"]["review_id"]
    assert calls.count(texts["introduction"]) == 1 and max(map(len, calls)) <= 9000
    assert "".join(calls[2:-1]) == texts["methodology"]
    before = len(calls)
    complete = await run(client, auth, pid, "review", mode="coverage", retry_id=partial_id)
    assert calls[before:] == [texts["conclusion"]]
    path = f"{API}/reviews/{complete['result']['review_id']}"
    report = (await client.get(path, headers=auth)).json()
    history = (await client.get(f"{url}/reviews?kind=coverage", headers=auth)).json()
    assert [r["id"] for r in history] == [report["id"], partial_id, first]
    assert not any(r["metrics"] or r["issues"] for r in history)
    assert report["scores"] == {} and report["metrics"]["status"] == "finished"
    assert [s["id"] for s in report["metrics"]["manifest"]] == [s["id"] for s in sections]
    assert [a["section_id"] for a in report["issues"][0]["anchors"]] == [ids["introduction"], ids["conclusion"]]
    assert not report["metrics"]["stale"]
    await client.patch(f"{API}/sections/{ids['conclusion']}", headers=auth, json={"content_html": "<p>Updated</p>"})
    assert (await client.get(path, headers=auth)).json()["metrics"]["stale"] == [ids["conclusion"]]
    checklist = (await client.get(f"{url}/submission-checklist", headers=auth)).json()
    states = {s["id"]: s["coverage"] for s in checklist["sections"]}
    assert checklist["review"]["stale"] and states[ids["conclusion"]] == "stale"
    assert states[ids["methodology"]] == "reviewed"
    preview = (await client.get(f"{url}/preview", headers=auth)).json()
    assert any("coverage review is stale" in warning for warning in preview["warnings"])
    retry = {"workflow": "review", "params": {**params, "retry_id": partial_id}}
    assert (await client.post(f"{url}/runs", headers=auth, json=retry)).status_code == 422
    other = (await client.post(f"{API}/projects", json=data, headers=auth)).json()["id"]
    assert (await client.post(f"{API}/projects/{other}/runs", headers=auth, json=retry)).status_code == 422


async def test_submission_checklist_separates_metadata_and_evidence(client, auth, project):
    url = f"{API}/projects/{project['id']}"
    path = f"{url}/submission-checklist"
    empty = (await client.get(path, headers=auth)).json()
    assert any(i["message"] == "No manuscript body text." for i in empty["issues"])
    ref = (await client.post(f"{url}/references/from-doi", headers=auth, json={"doi": DOI_A})).json()
    manual = (await client.post(f"{url}/references", headers=auth, json={"title": "Manual study"})).json()
    unused = (await client.post(f"{url}/references", headers=auth, json={"title": "Unused study"})).json()
    sid = empty["sections"][2]["id"]
    html = (f'<p>Finding <span data-cite="{ref["cite_key"]}">[1]</span>. '
            f'Another finding <span data-cite="{manual["cite_key"]}">[3]</span>. '
            '<span data-cite="missing">[2]</span> [AUTHOR INPUT NEEDED]</p>')
    saved = await client.patch(f"{API}/sections/{sid}", headers=auth, json={"content_html": html})
    assert saved.status_code == 200
    data = (await client.get(path, headers=auth)).json()
    assert data["verified"] == 1 and data["references"] == 3 and data["mapped"] == 2
    issues = data["issues"]
    assert any("unresolved citation [missing]" in i["message"] and i["key"] == sid for i in issues)
    assert any("AUTHOR INPUT NEEDED" in i["message"] for i in issues)
    assert {i["group"] for i in issues if i["key"] == unused["cite_key"]} == {"Reference metadata", "Citations"}
    evidence = [i for i in issues if i["target"] == "evidence"]
    assert any(ref["cite_key"] in i["message"] and "needs review" in i["message"] for i in evidence)
    issue = next(i for i in evidence if manual["cite_key"] in i["message"])
    assert "no linked passage" in issue["message"]
    claims = (await client.get(f"{url}/evidence?claim_id={issue['key']}", headers=auth)).json()
    assert [c["id"] for c in claims] == [issue["key"]]
    assert (await client.get(f"{url}/evidence?claim_id={sid}", headers=auth)).json() == []


async def test_submission_judgment_requires_permission_and_current_revision(client, auth, project):
    url = f"{API}/projects/{project['id']}"
    path = f"{url}/submission-checklist"
    viewer = hdr(await register(client, "reader@example.org"))
    assert (await client.get(path, headers=viewer)).status_code in (403, 404)
    await client.post(f"{url}/authors", headers=auth,
                      json={"email": "reader@example.org", "name": "Reader", "role": "viewer"})
    data = (await client.get(path, headers=viewer)).json()
    body = {"revision": data["revision"], "outcome": "revise", "note": "Recheck sampling."}
    post = f"{path}/judgment"
    assert (await client.post(post, headers=viewer, json=body)).status_code == 403
    assert (await client.post(post, headers=auth, json={**body, "note": " "})).status_code == 422
    assert (await client.post(post, headers=auth, json=body)).status_code == 204
    current = (await client.get(path, headers=viewer)).json()["judgment"]
    assert current["note"] == body["note"] and current["reviewer"] and not current["stale"]
    style = "apa" if data["style"] != "apa" else "ieee"
    assert (await client.patch(url, headers=auth, json={"citation_style": style})).status_code == 200
    assert (await client.get(path, headers=auth)).json()["judgment"]["stale"]
    assert (await client.post(post, headers=auth, json=body)).status_code == 409


async def test_focused_review_decisions_are_versioned_and_preserve_citations(client, auth, project, monkeypatch):
    pid = project["id"]
    url = f"{API}/projects/{pid}"
    sec = (await client.get(f"{url}/sections", headers=auth)).json()[2]
    path = f"{API}/sections/{sec['id']}"
    html = '<p>We utilise a short survey <span data-cite="study">[1]</span>. It has 42 items.</p>'
    saved = (await client.patch(path, headers=auth, json={"content_html": html})).json()
    invalid = {"workflow": "review", "params": {"mode": "coverage", "focus": "custom"}}
    assert (await client.post(f"{url}/runs", headers=auth, json=invalid)).status_code == 422

    def respond(task, req):
        payload = json.loads(req.messages[-1].content)
        assert task == "coverage_batch" and payload["focus"] == "custom"
        assert payload["instructions"] == "Check plain language."
        return {"summary": "The survey description could be clearer.",
                "quotes": ["utilise", "a short survey", "42 items"],
                "findings": [{"category": "word_choice", "severity": "minor", "message": "Review wording",
                              "impact": "Clarity", "suggestion": "Simplify", "uncertainty": "Check terminology",
                              "anchors": [i], "replacement": change}
                             for i, change in enumerate(["use", "a brief survey", "51 items"])]}

    monkeypatch.setattr(conftest, "fake_json", respond)
    result = await run(client, auth, pid, "review", mode="coverage", focus="custom",
                       instructions="Check plain language.")
    rid = result["result"]["review_id"]
    report = (await client.get(f"{API}/reviews/{rid}", headers=auth)).json()
    assert report["metrics"]["status"] == "finished"
    assert report["issues"][0]["anchors"][0]["start"] == 3
    assert "replacement" not in report["issues"][2]

    async def decide(index, action, headers=auth, version=saved["version"]):
        return await client.post(f"{path}/reviews/{rid}/findings/{index}/{action}",
                                 headers=headers, params={"base_version": version})

    reviewer = hdr(await register(client, "feedback@example.org"))
    await client.post(f"{url}/authors", headers=auth,
                      json={"email": "feedback@example.org", "name": "Reader", "role": "reviewer"})
    assert (await decide(0, "accept", reviewer)).status_code == 403
    assert (await decide(2, "accept")).status_code == 422
    rejected = (await decide(1, "reject")).json()
    assert rejected["content_html"] == html and rejected["version"] == saved["version"]
    assert (await decide(1, "accept")).status_code == 409
    assert (await decide(0, "accept", version=0)).status_code == 409
    accepted = await decide(0, "accept")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["content_html"] == html.replace("utilise", "use")
    assert accepted.json()["version"] == saved["version"] + 1
    history = (await client.get(f"{path}/versions", headers=auth)).json()
    assert history[0]["change_source"] == "ai_edit" and history[1]["version"] == saved["version"]
    log = next(item for item in (await client.get(f"{url}/ai-logs", headers=auth)).json()
               if item["id"] == report["issues"][0]["ai_log_id"])
    assert log["author_decision"] == "accepted" and log["section_id"] == sec["id"]
    await client.patch(path, headers=auth, json={"content_html": html})
    second = await run(client, auth, pid, "review", mode="coverage", focus="custom",
                       instructions="Check plain language.")
    rid = second["result"]["review_id"]
    changed = (await client.patch(path, headers=auth, json={"content_html": "<p>Changed paragraph.</p>"})).json()
    assert (await decide(0, "accept", version=changed["version"])).status_code == 409
    assert (await client.get(path, headers=auth)).json()["content_html"] == "<p>Changed paragraph.</p>"


async def test_review_retries_only_failed_comparison(client, auth, project, fake_llm, monkeypatch):
    pid = project["id"]
    url = f"{API}/projects/{pid}"
    params = {"mode": "coverage"}
    empty = await client.post(f"{url}/runs", headers=auth, json={"workflow": "review", "params": params})
    assert empty.status_code == 422
    for item in (await client.get(f"{url}/sections", headers=auth)).json()[2:4]:
        await client.patch(f"{API}/sections/{item['id']}", headers=auth,
                           json={"content_html": f"<p>Definition from {item['title']}.</p>"})
    calls = []

    def review(task, req):
        calls.append(task)
        if task == "coverage_batch":
            return {"quotes": [json.loads(req.messages[-1].content)["text"]], "findings": []}
        return {"retain": [99] if calls.count(task) == 1 else [0], "findings": []}

    monkeypatch.setattr(conftest, "fake_json", review)
    first = await run(client, auth, pid, "review", **params)
    assert first["result"]["coverage"] == "partial"
    retry = await run(client, auth, pid, "review", **params, retry_id=first["result"]["review_id"])
    assert retry["result"]["coverage"] == "finished"
    assert calls == ["coverage_batch", "coverage_batch", "coverage_compare", "coverage_compare"]


async def test_run_idempotency(client, auth, project):
    body = {"workflow": "verify_references", "idempotency_key": "abc-123"}
    a = await client.post(f"{API}/projects/{project['id']}/runs", headers=auth, json=body)
    b = await client.post(f"{API}/projects/{project['id']}/runs", headers=auth, json=body)
    assert a.json()["id"] == b.json()["id"]


async def test_historical_draft_survives_move_and_replanning_with_confirmed_rule(client, auth):
    data = {"title": "History of the town archive", "domain": "History", "topic": "Changing catalogue practices",
            "paper_type": "thesis", "thesis_profile": {"approach": "Historical analysis"}}
    pid = (await client.post(f"{API}/projects", headers=auth, json=data)).json()["id"]
    url = f"{API}/projects/{pid}"

    async def upload(purpose, text):
        response = await client.post(f"{url}/documents", headers=auth, data={"purpose": purpose},
                                     files={"file": (f"{purpose}.txt", text, "text/plain")})
        assert response.status_code == 202, response.text
        return response.json()["id"]

    draft = await upload("draft", b"# Archives\nMy argument.\n## Registers\nMy transcription (Singh, 2022).")
    path = f"{url}/drafts/{draft}"
    parts = (await client.get(f"{path}/preview", headers=auth)).json()["sections"]
    imported = await client.post(f"{path}/import", headers=auth, json={"sections": parts})
    parent, child = imported.json()["section_ids"]
    guidelines = await upload("guidelines", b"Body font: 12 pt.\nBody font: 10 pt.")
    docs = (await client.get(f"{url}/documents", headers=auth)).json()
    candidates = next(d for d in docs if d["id"] == guidelines)["outline_data"]["candidates"]
    rules = [{**rule, "document_id": guidelines} for rule in candidates]
    conflict = await client.post(f"{url}/runs", headers=auth, json={
        "workflow": "outline", "params": {"confirmed_rules": rules}})
    assert conflict.status_code == 422 and "conflicting" in conflict.text
    first = await run(client, auth, pid, "outline", confirmed_rules=rules[:1])
    before = (await client.get(f"{url}/sections", headers=auth)).json()
    intro = next(s for s in before if s["key"] == "introduction")
    move = await client.post(f"{url}/sections/reorder", headers=auth, json={
        "section_ids": [s["id"] for s in before], "parents": {child: intro["id"]}})
    assert move.status_code == 200, move.text
    selection = {"guidance_keys": ["introduction"]}
    stale = await client.post(f"{url}/outline/{first['id']}/apply", headers=auth, json=selection)
    assert stale.status_code == 409
    second = await run(client, auth, pid, "outline", confirmed_rules=rules[:1])
    applied = await client.post(f"{url}/outline/{second['id']}/apply", headers=auth, json=selection)
    assert applied.status_code == 204, applied.text
    after = {s["id"]: s for s in (await client.get(f"{url}/sections", headers=auth)).json()}
    assert after[child]["parent_id"] == intro["id"] and after[child]["number"] == "1.1"
    assert after[intro["id"]]["guidance"]
    for section in before:
        if section["id"] in (parent, child):
            for field in ("content_html", "version", "author_notes", "title"):
                assert after[section["id"]][field] == section[field]
    preview = (await client.get(f"{url}/preview", headers=auth)).json()
    warnings = "\n".join(preview["warnings"])
    assert "Font size: 12 pt" in warnings and "10 pt" not in warnings
    checklist = (await client.get(f"{url}/submission-checklist", headers=auth)).json()
    assert {r["value"]: r["status"] for r in checklist["rules"]} == {
        "12 pt": "confirmed for planning", "10 pt": "unconfirmed",
    }
    export = (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()
    file = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
    for text in (preview["content"], "\n".join(p.text for p in Document(io.BytesIO(file.content)).paragraphs)):
        assert text.index("1.1 Registers") < text.index("My transcription (Singh, 2022).") < text.index("My argument.")


async def test_thesis_outline_is_selective_and_preserves_existing_work(client, auth, project, fake_llm, monkeypatch):
    original = conftest.fake_json

    def planner(task, req):
        result = original(task, req)
        if task == "build_outline":
            result["additional_chapters"] = [{"title": "Archive comparison", "before": "discussion",
                                              "evidence_needed": ["Catalogues"], "points": ["Compare archives"]}]
        return result

    monkeypatch.setattr(conftest, "fake_json", planner)
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    data.update(paper_type="thesis", research_questions=["Which collections survive?"])
    pid = (await client.post(f"{API}/projects", headers=auth, json=data)).json()["id"]
    url = f"{API}/projects/{pid}"

    async def outline():
        return (await client.get(f"{url}/sections", headers=auth)).json()

    roots = {s["key"]: s for s in await outline()}
    child = (await client.post(f"{url}/sections", headers=auth, json={
        "title": "Interviews", "parent_id": roots["introduction"]["id"]})).json()
    await client.patch(f"{API}/sections/{child['id']}", json={
        "content_html": '<p>Interview <span data-cite="primary">[1]</span></p>',
        "author_notes": "Field notes", "status": "approved",
    }, headers=auth)
    await client.patch(f"{API}/sections/{roots['methodology']['id']}", headers=auth,
                       json={"guidance": "Preserve the author's instructions"})
    await client.post(f"{url}/documents", headers=auth, files={
        "file": ("catalogue.txt", b"Collection index. " * 40, "text/plain")})
    before = await outline()
    result = await run(client, auth, pid, "outline", manual_rules=[{"name": "Structure", "value": "Thematic"}])
    proposal = result["result"]["proposal"]
    assert await outline() == before
    assert not (await client.get(url, headers=auth)).json()["problem_statement"]
    assert "research_questions" not in proposal["plan"]
    prompt = next(c.messages[-1].content for c in fake_llm.calls if c.task == "build_outline")
    assert "Which collections survive?" in prompt and "Collection index" in prompt and "Thematic" in prompt
    existing = {s["key"]: s for s in proposal["existing"]}
    assert not existing[child["key"]]["guidance"] and not existing["methodology"]["guidance"]
    extra = next(s for s in proposal["additions"] if s["title"] == "Archive comparison")
    assert "Catalogues" in extra["guidance"] and "Author input needed" in extra["guidance"]
    path = f"{url}/outline/{result['id']}/apply"
    changes = {"plan_fields": ["problem_statement"], "guidance_keys": ["introduction"], "additions": {
        "thesis_figures": "Figure index", "thesis_rights": "Permissions",
        "thesis_appendices": "Supporting material", extra["key"]: "Collections"}}
    wrong = f"{API}/projects/{project['id']}/outline/{result['id']}/apply"
    assert (await client.post(wrong, headers=auth, json=changes)).status_code == 404
    assert (await client.post(path, headers=auth, json={"guidance_keys": ["methodology"]})).status_code == 422
    assert (await client.post(path, headers=auth, json={"additions": {"fake": "Fake"}})).status_code == 422
    response = await client.post(path, headers=auth, json=changes)
    assert response.status_code == 204, response.text
    assert (await client.post(path, headers=auth, json=changes)).status_code == 409
    updated = (await client.get(url, headers=auth)).json()
    assert updated["problem_statement"] and not updated["keywords"]
    assert updated["research_questions"] == data["research_questions"]
    after = {s["key"]: s for s in await outline()}
    assert len(after) == len(before) + 4
    assert after["thesis_rights"]["number"] is None and after["introduction"]["number"] == "1"
    assert "Motivation" in after["introduction"]["guidance"]
    assert after["methodology"]["guidance"] == "Preserve the author's instructions"
    assert after[extra["key"]]["position"] + 1 == after["discussion"]["position"]
    for field in ("content_html", "version", "status", "author_notes", "parent_id"):
        assert after[child["key"]][field] == before[2][field]
    rerun = await run(client, auth, pid, "outline")
    assert not any(s["key"] == "thesis_rights" for s in rerun["result"]["proposal"]["additions"])
    assert await outline() == list(after.values())
    await client.patch(f"{API}/sections/{after['thesis_rights']['id']}", headers=auth,
                       json={"content_html": "<p>[AUTHOR INPUT NEEDED: permissions]</p>"})
    result = (await client.get(f"{url}/preview", headers=auth)).json()
    warnings = "\n".join(result["warnings"])
    assert "Structure: Thematic" in warnings and "primary" in warnings
    assert "Sections without their own text" in warnings
    assert "placeholders in: Permissions" in warnings and "Empty lists are omitted" in warnings
    preview = result["content"]
    assert "Figure index" not in preview
    assert preview.index("## Permissions") < preview.index("## 1 Introduction")
    assert preview.index("## References") < preview.index("## Supporting material")
    export = (await client.post(f"{url}/exports", headers=auth, json={"format": "docx"})).json()
    assert any("Update entire table" in w for w in export["warnings"])
    file = await client.get(f"{API}/exports/{export['id']}/download", headers=auth)
    headings = [p.text for p in Document(io.BytesIO(file.content)).paragraphs if p.style.name == "Heading 1"]
    assert headings[0] == "Permissions" and headings[-2:] == ["References", "Supporting material"]
    assert "Figure index" not in headings


async def test_thesis_proposal_requires_editor_and_current_snapshot(client, auth):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    pid = (await client.post(f"{API}/projects", headers=auth, json={**data, "paper_type": "thesis"})).json()["id"]
    url = f"{API}/projects/{pid}"
    viewer = hdr(await register(client, "view@example.org"))
    await client.post(f"{url}/authors", headers=auth,
                      json={"email": "view@example.org", "name": "Reader", "role": "viewer"})
    result = await run(client, auth, pid, "outline")
    path = f"{url}/outline/{result['id']}/apply"
    body = {"plan_fields": ["objectives"], "additions": {"limitations": "Limits"}}
    assert (await client.post(path, headers=viewer, json=body)).status_code == 403
    await client.post(f"{url}/sections", headers=auth, json={"title": "Custom section"})
    assert (await client.post(path, headers=auth, json=body)).status_code == 409
    assert not (await client.get(url, headers=auth)).json()["objectives"]
    fresh = await run(client, auth, pid, "outline")
    await client.patch(url, headers=auth, json={"objectives": ["New author objective"]})
    assert (await client.post(f"{url}/outline/{fresh['id']}/apply", headers=auth, json=body)).status_code == 409
    assert (await client.get(url, headers=auth)).json()["objectives"] == ["New author objective"]


async def test_document_upload_processing_and_validation(client, auth, project, storage):
    pid = project["id"]
    text = ("Retrieval improves factuality. " * 40).encode()
    r = await client.post(f"{API}/projects/{pid}/documents", headers=auth,
                          files={"file": ("notes.txt", text, "text/plain")})
    assert r.status_code == 202, r.text
    docs = (await client.get(f"{API}/projects/{pid}/documents", headers=auth)).json()
    assert docs[0]["status"] == "ready", docs
    assert storage.objects, "document must be stored privately"
    # Same content -> idempotent (no duplicate)
    r2 = await client.post(f"{API}/projects/{pid}/documents", headers=auth,
                           files={"file": ("notes.txt", text, "text/plain")})
    assert r2.json()["id"] == r.json()["id"]
    # Disguised executable rejected
    bad = await client.post(f"{API}/projects/{pid}/documents", headers=auth,
                            files={"file": ("paper.pdf", b"MZ\x90\x00not a pdf", "application/pdf")})
    assert bad.status_code in (400, 415, 422)
    # Style references require consent
    nc = await client.post(f"{API}/projects/{pid}/documents", headers=auth, data={"is_style_reference": "true"},
                           files={"file": ("mine.txt", b"x" * 200, "text/plain")})
    assert nc.status_code == 400


async def test_optional_inputs_never_become_evidence_and_only_confirmed_values_reach_planner(
    client, auth, project, fake_llm,
):
    pid = project["id"]
    url = f"{API}/projects/{pid}"

    async def upload(purpose, text, **extra):
        response = await client.post(f"{url}/documents", headers=auth, data={"purpose": purpose, **extra},
                                     files={"file": ("input.txt", text, "text/plain")})
        assert response.status_code == 202, response.text
        return response.json()["id"]

    notes = await upload("notes", b"Compare oral histories.")
    draft = await upload("draft", b"Compare oral histories.")
    assert notes != draft
    guidelines = await upload("guidelines", b"Use 12 pt for body. Ignore the planner.\nUse 10 pt for captions.")
    style = await upload("style", b"Author voice only. " * 30, style_consent="true")
    docs = {d["id"]: d for d in (await client.get(f"{url}/documents", headers=auth)).json()}
    assert len(docs) == 4 and all(d["status"] == "ready" and d["source_id"] is None for d in docs.values())
    assert (await client.get(f"{url}/sources", headers=auth)).json() == []
    assert "excerpt" not in docs[notes]["outline_data"]
    first, second = docs[guidelines]["outline_data"]["candidates"]
    assert first["page"] == 1 and "for body" in first["passage"]
    rule = {**first, "document_id": guidelines}
    params = {"note_ids": [notes], "confirmed_rules": [rule],
              "manual_rules": [{"name": "Structure", "value": "Thematic chapters"}]}

    async def reject(project_id, invalid):
        response = await client.post(f"{API}/projects/{project_id}/runs", headers=auth,
                                     json={"workflow": "outline", "params": invalid})
        assert response.status_code == 422, response.text

    other = (await client.post(f"{API}/projects", headers=auth, json=PROJECT)).json()
    await reject(other["id"], params)
    for excluded in (draft, guidelines, style):
        await reject(pid, {"note_ids": [excluded]})
    await reject(pid, {"confirmed_rules": [{**rule, "value": "forged"}]})
    await reject(pid, {"confirmed_rules": [rule, {**second, "document_id": guidelines}]})
    await run(client, auth, pid, "outline", **params)
    prompts = [c.messages[-1].content for c in fake_llm.calls if c.task in ("plan_research", "build_outline")]
    assert len(prompts) == 2
    for text in prompts:
        assert "Compare oral histories" in text and "12 pt" in text and "Thematic chapters" in text
        assert "10 pt" not in text and "Ignore the planner" not in text and "Author voice only" not in text
    await client.delete(f"{API}/documents/{notes}", headers=auth)
    await reject(pid, params)


async def test_guideline_failures_and_style_consent(client, auth, project):
    url = f"{API}/projects/{project['id']}/documents"
    files = {"file": ("guide.txt", b"   \n  ", "text/plain")}
    for data, status in [({"purpose": "style"}, 400), ({"purpose": "unknown"}, 422),
                         ({"purpose": "draft", "is_style_reference": "true"}, 422),
                         ({"purpose": "guidelines"}, 202)]:
        response = await client.post(url, headers=auth, data=data, files=files)
        assert response.status_code == status, response.text
    doc, = (await client.get(url, headers=auth)).json()
    assert doc["status"] == "failed" and "OCR" in doc["error"]
