from app.services.documents import PageText
from app.services.paper_rewrite import chunk_paragraphs, parse_paper
from tests.conftest import register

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


async def test_rewrite_job_end_to_end(client):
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


async def test_recheck_improves_section_using_prior_feedback(client, fake_llm):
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
