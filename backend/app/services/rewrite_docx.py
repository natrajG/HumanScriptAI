"""Convert validated Word content into the same ordered blocks used by PDF rewrites."""

import base64
import re
from io import BytesIO

from docx import Document
from docx.table import Table

from app.services.documents import InvalidDocument


def word_layout(data: bytes) -> list[dict]:
    doc = Document(BytesIO(data))
    blocks = []
    number = 0
    if doc.element.body.xpath("./w:altChunk|.//w:sdt|.//w:ins|.//w:del"):
        raise InvalidDocument("Accept tracked changes or convert embedded Word content to PDF first.")
    for block in doc.iter_inner_content():
        if block._element.xpath(".//m:oMath|.//w:object|.//w:pict|.//w:altChunk"):
            raise InvalidDocument("Embedded Word math or objects require PDF upload to preserve their layout.")
        if isinstance(block, Table):
            if block._element.xpath(".//w:drawing|.//w:tbl|.//w:gridSpan|.//w:vMerge|.//w:hyperlink"):
                raise InvalidDocument("Complex Word tables require PDF upload.")
            rows = [[cell.text for cell in row.cells] for row in block.rows]
            if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
                raise InvalidDocument("Unsupported Word table layout.")
            blocks.append({"kind": "table", "rows": rows, "widths": [1] * len(rows[0])})
            continue
        style = block.style.name if block.style else ""
        text = block.text.strip()
        if block._element.xpath(".//w:drawing"):
            drawings = block._element.xpath(".//w:drawing")
            for drawing in drawings:
                links = drawing.xpath('.//*[local-name()="blip"]/@*[local-name()="embed"]')
                sizes = drawing.xpath('.//*[local-name()="extent"]')
                if (not links or not sizes or links[0] not in doc.part.related_parts
                        or any(not (sizes[0].get(axis) or "").isdigit() or int(sizes[0].get(axis)) <= 0
                               for axis in ("cx", "cy"))):
                    raise InvalidDocument("Linked or unsupported Word drawing. Upload a PDF instead.")
                image = doc.part.related_parts[links[0]]
                if image.content_type not in ("image/png", "image/jpeg"):
                    raise InvalidDocument("Only embedded PNG and JPEG figures are supported in Word documents.")
                blocks.append({"kind": "figure", "png": base64.b64encode(image.blob).decode(),
                               "width": int(sizes[0].get("cx")) / 12700, "height": int(sizes[0].get("cy")) / 12700})
        if not text:
            continue
        for link in block.hyperlinks:
            if link.url and link.url != link.text:
                text = text.replace(link.text, f"{link.text} ({link.url})", 1)
        kind = "paragraph"
        if style == "Title":
            kind = "title"
        elif style.startswith("Heading"):
            kind = "h1" if style == "Heading 1" else "h2"
        elif style.startswith("Caption"):
            kind = "caption"
        elif style.startswith("List Bullet"):
            text = "- " + text
        elif style.startswith("List Number"):
            number += 1
            text = f"{number}. {text}"
        elif block._element.xpath("./w:pPr/w:numPr"):
            raise InvalidDocument("Custom Word numbering requires PDF upload to preserve the markers.")
        elif text.lower().rstrip(":") in ("references", "bibliography"):
            kind = "h1"
        elif re.fullmatch(r"[^=\n]{1,45}[=≤≥].*\(\d+[a-z]?\)", text):
            # A numbered display equation is layout, not prose for the writer.
            kind = "p"
        elif re.match(r"^(?:Fig\.|Figure|Table)\s+\d+[.:]\s", text):
            kind = "caption"
        elif style == "Normal" and block.runs and all(r.bold for r in block.runs if r.text.strip()):
            if re.fullmatch(r"\d+\.\d+\.?\s+[A-Z].{1,100}", text) and not text.endswith("."):
                kind = "h2"
            elif re.fullmatch(r"(?:Abstract|Highlights|Declaration of (?:Generative AI Use|Competing Interest))",
                              text, re.I) or (re.fullmatch(r"\d+\.\s+[A-Z].{1,90}", text) and not text.endswith(".")):
                kind = "h1"
        blocks.append({"kind": kind, "text": text})
    if blocks and blocks[0]["kind"] == "paragraph":
        for i, item in enumerate(blocks[:7]):
            if item["kind"] == "h1" and item["text"].casefold() in {"abstract", "highlights"}:
                if i >= 2 and any(b["text"].upper().startswith("ORCID:") for b in blocks[1:i]):
                    blocks[0]["kind"] = "title"
                    for author in blocks[1:i]:
                        author["kind"] = "author"
                break
            if item["kind"] != "paragraph":
                break
    return blocks
