import io
import json
import zipfile

from botocore.exceptions import ClientError
from docx import Document
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pypdf import PdfReader

from app.services import storage
from tests.conftest import PROJECT, hdr, register

API = "/api/v1"


def png():
    out = io.BytesIO()
    info = PngInfo()
    info.add_text("Author", "Private uploader")
    Image.new("RGB", (120, 60), "blue").save(out, "PNG", pnginfo=info)
    return out.getvalue()


async def create(client, auth, url, caption, image=None, **extra):
    data = {"kind": "figure", "caption": caption, "alt": "Description of results", "origin": "Own work",
            "permission": "Owned", "attribution": "Public credit", "approved": True, **extra}
    files = {"file": ("figure.png", image, "image/png")} if image else None
    return await client.post(f"{url}/assets", headers=auth, data={"metadata": json.dumps(data)}, files=files)


def place(asset):
    return f'<figure data-asset="{asset["id"]}"></figure>'


def xref(asset):
    return f'<span data-xref="{asset["asset_id"]}"></span>'


async def test_diagram_requires_verified_versioned_source_and_render(client, auth, project):
    url = f"{API}/projects/{project['id']}"
    steps = [{"label": "Screen", "shape": "oval", "arrow": "forward"},
             {"label": "Review", "shape": "box", "arrow": "none"}]
    diagram = {"steps": steps, "layout": "horizontal", "theme": "blue", "ratio": "16:9"}
    for invalid in ({"approved": False}, {"diagram": {**diagram, "steps": steps[:1]}},
                    {"diagram": {**diagram, "svg": "<svg/>"}}, {"diagram": {**diagram, "theme": "custom"}},
                    {"kind": "table", "rows": [["A"], ["B"]]}):
        fields = {"diagram": diagram, **invalid}
        response = await create(client, auth, url, "Flow", None if "rows" in fields else png(), **fields)
        assert response.status_code == 422
    first = (await create(client, auth, url, "Flow", png(), diagram=diagram)).json()
    assert first["diagram"] == diagram
    revision = {**diagram, "layout": "vertical"}
    for missing in ({}, {"diagram": revision}):
        response = await create(client, auth, url, "Update", previous_id=first["id"], **missing)
        assert response.status_code == 422
    updated = (await create(client, auth, url, "Update", png(), previous_id=first["id"], diagram=revision)).json()
    assert updated["asset_id"] == first["asset_id"] and updated["version"] == 2
    versions = (await client.get(f"{url}/assets", headers=auth)).json()
    assert {v["version"]: v["diagram"] for v in versions} == {1: diagram, 2: revision}


async def test_asset_revisions_restore_reorder_and_exports(client, auth):
    data = {key: PROJECT[key] for key in ("title", "domain", "topic")}
    project = (await client.post(f"{API}/projects", headers=auth, json={**data, "paper_type": "thesis"})).json()
    url = f"{API}/projects/{project['id']}"
    await client.post(f"{url}/sections", headers=auth, json={"key": "thesis_figures", "title": "Figure index"})
    sections = (await client.get(f"{url}/sections", headers=auth)).json()
    paths = {s["key"]: f"{API}/sections/{s['id']}" for s in sections}
    first = (await create(client, auth, url, "Original label", png())).json()
    second = (await create(client, auth, url, "Second image", png())).json()
    table = (await create(client, auth, url, "Measurements", kind="table",
                          rows=[["Group", "Count"], ["Control", "27"]])).json()
    image = await client.get(f"{url}/assets/{first['id']}/image", headers=auth)
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert b"Private uploader" not in image.content and Image.open(io.BytesIO(image.content)).size == (120, 60)
    intro = paths["introduction"]

    async def save(path, html):
        result = await client.patch(path, headers=auth, json={"content_html": html, "change_source": "autosave"})
        assert result.status_code == 200, result.text
        return result.json()

    saved = await save(intro, place(first))
    assert saved["status"] == "drafted" and saved["content_text"] == "[Figure or table]"
    await save(paths["methodology"], place(second) + place(table))
    await save(paths["conclusion"], f"<p>Compare {xref(first)} and {xref(table)}.</p>")

    async def preview():
        result = await client.get(f"{url}/preview", headers=auth)
        assert result.status_code == 200, result.text
        return result.json()["content"]

    assert "Compare Figure 1 and Table 1." in await preview()
    revised = (await create(client, auth, url, "Corrected label", previous_id=first["id"])).json()
    assert revised["asset_id"] == first["asset_id"] and revised["version"] == 2
    duplicate = await client.patch(paths["discussion"], headers=auth, json={"content_html": place(revised)})
    assert duplicate.status_code == 422
    assert (await create(client, auth, url, "Stale", previous_id=first["id"])).status_code == 409
    assert "Corrected label" not in await preview()
    await save(intro, place(revised))
    ids = [s["id"] for s in sections]
    i, j = [next(k for k, s in enumerate(sections) if s["key"] == key) for key in ("introduction", "methodology")]
    ids[i], ids[j] = ids[j], ids[i]
    assert (await client.post(f"{url}/sections/reorder", headers=auth, json={"section_ids": ids})).status_code == 200
    text = await preview()
    assert "Compare Figure 2 and Table 1." in text and "Figure 2: Corrected label" in text
    assert text.index("Figure index") < text.index("List of tables") < text.index("1 Methodology")
    assert "List of figures" not in text
    assert text.count("data:image/png;base64,") == 2 and "| Control | 27 |" in text
    library = (await client.get(f"{url}/assets", headers=auth)).json()
    assert {a["label"]: a["id"] for a in library if a["section_id"]} == {
        "Figure 1": second["id"], "Figure 2": revised["id"], "Table 1": table["id"],
    }

    async def download(fmt):
        item = (await client.post(f"{url}/exports", headers=auth, json={"format": fmt})).json()
        assert item["status"] == "ready", item
        return (await client.get(f"{API}/exports/{item['id']}/download", headers=auth)).content

    word = Document(io.BytesIO(await download("docx")))
    assert len(word.inline_shapes) == 2 and word.tables[0].cell(1, 1).text == "27"
    assert "Description of results" in word.element.xml
    pdf = PdfReader(io.BytesIO(await download("pdf")))
    assert sum(len(page.images) for page in pdf.pages) == 2
    latex = zipfile.ZipFile(io.BytesIO(await download("latex")))
    assert latex.read(f"assets/{revised['id']}.png") == image.content
    assert f"assets/{first['id']}.png" not in latex.namelist()
    source = latex.read("main.tex").decode()
    assert r"\includegraphics" in source
    assert source.count(r"\begin{tabular}") == source.count(r"\end{tabular}") == 1
    grid = source.split(r"\begin{tabular}")[1].split(r"\end{tabular}")[0]
    assert grid.index("{Group} & {Count}") < grid.index("{Control} & {27}")
    for output in (source, "\n".join(p.text for p in word.paragraphs), "\n".join(p.extract_text() for p in pdf.pages)):
        assert "Compare Figure 2 and Table 1." in output and "Figure 2: Corrected label" in output
        assert "Public credit" in output and "Original label" not in output
    history = (await client.get(f"{intro}/versions", headers=auth)).json()
    assert len(history) == 2
    restored = await client.post(f"{intro}/versions/{history[-1]['id']}/restore", headers=auth)
    assert restored.json()["content_html"] == place(first)
    assert "Figure 2: Original label" in await preview()


async def test_asset_validation_missing_files_and_project_scope(client, auth, project, monkeypatch):
    url = f"{API}/projects/{project['id']}"
    viewer = hdr(await register(client, "asset-reader@example.org"))
    assert (await client.get(f"{url}/assets", headers=viewer)).status_code == 404
    await client.post(f"{url}/authors", headers=auth,
                      json={"name": "Reader", "email": "asset-reader@example.org", "role": "viewer"})
    assert (await create(client, viewer, url, "Not allowed", png())).status_code == 403
    assert (await create(client, auth, url, "Invalid", b"not a PNG")).status_code == 422
    assert (await create(client, auth, url, "Invalid", kind="table", rows=[["A"], ["B", "C"]])).status_code == 422
    figure = (await create(client, auth, url, "Draft", png(), approved=False)).json()
    other = (await client.post(f"{API}/projects", headers=auth, json=PROJECT)).json()
    other_url = f"{API}/projects/{other['id']}"
    assert (await client.get(f"{other_url}/assets/{figure['id']}/image", headers=auth)).status_code == 404
    assert (await create(client, auth, other_url, "Copy", previous_id=figure["id"])).status_code == 404
    other_section = (await client.get(f"{other_url}/sections", headers=auth)).json()[2]
    for html in (place(figure), f"<p>{xref(figure)}</p>"):
        result = await client.patch(f"{API}/sections/{other_section['id']}", headers=auth, json={"content_html": html})
        assert result.status_code == 422
    section = (await client.get(f"{url}/sections", headers=auth)).json()[2]
    path = f"{API}/sections/{section['id']}"
    duplicate = await client.patch(path, headers=auth, json={"content_html": place(figure) * 2})
    assert duplicate.status_code == 422
    assert (await client.patch(path, headers=auth, json={"content_html": place(figure)})).status_code == 200
    assert (await client.get(f"{url}/assets/{figure['id']}/image", headers=viewer)).status_code == 200
    options = {"format": "latex", "anonymous": True}
    handoff = (await client.post(f"{url}/handoff/preview", headers=auth, json=options)).json()
    assert handoff["checklist"]["visuals"][0]["approved"] is False
    assert any("low pixel width" in warning for warning in handoff["warnings"])

    async def missing(key):
        raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    monkeypatch.setattr(storage, "get_bytes", missing)
    freeze = {"options": options, "preview_token": handoff["preview_token"], "confirmed": True}
    assert (await client.post(f"{url}/handoff", headers=auth, json=freeze)).status_code == 409
    preview = (await client.get(f"{url}/preview", headers=auth)).json()
    assert "[Missing image]" in preview["content"]
    assert any("image file missing" in w for w in preview["warnings"])
    assert any("approval" in w for w in preview["warnings"])
    await client.patch(path, headers=auth, json={"content_html": f"<p>{xref(figure)}</p>"})
    preview = (await client.get(f"{url}/preview", headers=auth)).json()
    assert "[Unplaced figure or table]" in preview["content"]
    assert any("cross-reference" in w for w in preview["warnings"])
