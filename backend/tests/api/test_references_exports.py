import io
import zipfile

from sqlalchemy import select

from app.models import User
from tests.conftest import DOI_A, DOI_B

API = "/api/v1"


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
        await client.patch(f"{API}/sections/{s['id']}", headers=auth, json={"content_html": html})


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
