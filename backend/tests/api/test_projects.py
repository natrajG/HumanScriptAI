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
