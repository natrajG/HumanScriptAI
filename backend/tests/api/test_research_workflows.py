from tests.conftest import DOI_A, DOI_B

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


async def test_run_idempotency(client, auth, project):
    body = {"workflow": "verify_references", "idempotency_key": "abc-123"}
    a = await client.post(f"{API}/projects/{project['id']}/runs", headers=auth, json=body)
    b = await client.post(f"{API}/projects/{project['id']}/runs", headers=auth, json=body)
    assert a.json()["id"] == b.json()["id"]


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
