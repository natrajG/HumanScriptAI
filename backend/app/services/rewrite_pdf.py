"""Read PDF prose and protected visual regions in page order for Rewrite Paper."""

import base64
import io
import threading
from collections.abc import Iterator

import pdfplumber
from pdfminer.pdfparser import PDFSyntaxError
from pdfplumber.page import Page
from pdfplumber.utils import get_bbox_overlap, objects_to_bbox

from app.services.documents import InvalidDocument

Box = tuple[float, float, float, float]
_render_lock = threading.Lock()  # PDFium cannot render concurrently in one process.


def _inside(obj: dict, box: Box) -> bool:
    x = (obj["x0"] + obj["x1"]) / 2
    y = (obj["top"] + obj["bottom"]) / 2
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _figures(page: Page, tables: list[Box]) -> Iterator[Box]:
    # Join connected vector shapes (including arrows) before capturing their labels.
    groups: list[Box] = []
    for obj in [*page.images, *page.rects, *page.curves, *page.lines]:
        if any(_inside(obj, box) for box in tables):
            continue
        if obj["width"] >= page.width * .95 and obj["height"] >= page.height * .95 and obj["object_type"] != "image":
            continue
        x, y, r, b = objects_to_bbox([obj])
        for other in groups.copy():
            if get_bbox_overlap((x - 4, y - 4, r + 4, b + 4), other):
                groups.remove(other)
                x, y, r, b = min(x, other[0]), min(y, other[1]), max(r, other[2]), max(b, other[3])
        groups.append((x, y, r, b))
    for x, y, r, b in groups:
        box = get_bbox_overlap((x - 1, y - 1, r + 1, b + 1), page.bbox)
        if box and r - x >= 12 and b - y >= 12 and not any(get_bbox_overlap(box, t) for t in tables):
            yield box


def _page_blocks(page: Page) -> list[dict]:
    regions: dict[Box, dict] = {}
    snapshots = []
    for table in page.find_tables():
        if len(table.rows) < 2 or len(table.columns) < 2:
            continue
        rows = table.extract()
        if (any(None in row for row in rows) or not any(any(row) for row in rows)
                or any(_inside(image, table.bbox) for image in page.images)):
            snapshots.append(table.bbox)
            continue
        widths = [col.bbox[2] - col.bbox[0] for col in table.columns]
        regions[table.bbox] = {"kind": "table", "rows": rows, "widths": widths}

    snapshots.extend(_figures(page, [*regions, *snapshots]))
    if snapshots:
        with _render_lock:
            image = page.to_image(resolution=min(144, 72 * 2400 / max(page.width, page.height))).original
        sx, sy = image.width / page.width, image.height / page.height
        for box in snapshots:
            x, y, r, b = box
            left, top = page.bbox[:2]
            crop = image.crop(((x - left) * sx, (y - top) * sy, (r - left) * sx, (b - top) * sy))
            buf = io.BytesIO()
            crop.save(buf, "PNG")
            regions[box] = {"kind": "figure", "png": base64.b64encode(buf.getvalue()).decode(),
                            "width": r - x, "height": b - y}
    text = page.filter(lambda obj: not any(_inside(obj, box) for box in regions)) if regions else page
    items = [(box[1], box[0], block) for box, block in regions.items()]
    last_bottom = None
    for line in text.extract_text_lines(return_chars=False):
        gap = last_bottom is not None and line["top"] - last_bottom > 6
        items.append((line["top"], line["x0"], {"kind": "line", "text": line["text"], "gap": gap}))
        last_bottom = line["bottom"]
    return [item[2] for item in sorted(items, key=lambda item: item[:2])]


def extract_layout(data: bytes) -> list[dict]:
    blocks = []
    size = 0
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                items = _page_blocks(page)
                size += sum(len(item.get("png", "")) for item in items)
                if size > 40 * 1024 * 1024:
                    raise InvalidDocument("PDF figures are too large to preserve. Split the document and retry.")
                blocks.extend(items)
                page.close()
    except (PDFSyntaxError, OSError, ValueError) as exc:
        raise InvalidDocument(f"Cannot read PDF layout: {exc}") from exc
    return blocks if any(b["kind"] != "line" for b in blocks) else []
