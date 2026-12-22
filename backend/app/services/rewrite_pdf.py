"""Read PDF prose and protected visual regions in page order for Rewrite Paper."""

import base64
import io
import re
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


def _column_start(page: Page, middle: float) -> float | None:
    """Require sustained prose on both sides of a mostly empty central gutter."""
    bands = [set(), set()]
    occupied = set()
    for char in page.chars:
        if not char["text"].strip():
            continue
        x = (char["x0"] + char["x1"]) / 2
        band = int(char["top"] // 20)
        if abs(x - middle) < 4:
            occupied.add(band)
        elif abs(x - middle) > page.width * .2:
            bands[int(x > middle)].add(band)
    paired = bands[0] & bands[1]
    clear = paired - occupied
    if len(clear) < 6 or len(clear) < .8 * len(paired):
        return None
    # A figure can push the first paired lines well below the start of the left column.
    return max(((band + 1) * 20 for band in occupied if band < min(clear)), default=page.bbox[1])


def _technical_regions(page: Page, middle: float) -> Iterator[Box]:
    """Capture ruled numeric tables without vertical borders and numbered display equations."""
    rules: dict[tuple[int, int], list[float]] = {}
    for edge in page.horizontal_edges:
        if edge["width"] >= page.width * .25:
            rules.setdefault((round(edge["x0"]), round(edge["x1"])), []).append(edge["top"])
    for (left, right), positions in rules.items():
        ys = sorted(set(positions))
        for top, header, bottom in zip(ys, ys[1:], ys[2:], strict=False):
            if not (6 < header - top < 45 and 15 < bottom - header < 240):
                continue
            box = (left - 1, top - 1, right + 1, bottom + 1)
            if sum(c["text"].isdigit() and _inside(c, box) for c in page.chars) >= 8:
                notes = [c for c in page.chars if left <= c["x0"] <= right and bottom - 3 < c["top"] < bottom + 7]
                if notes and min(c["x0"] for c in notes) < left + 12 and any(
                    c["text"] in ("*", "∗", "†") for c in notes
                ):
                    box = (box[0], box[1], box[2], max(c["bottom"] for c in notes) + 1)
                yield box

    for side in (False, True):
        part = page.filter(lambda c, right=side: ((c["x0"] + c["x1"]) / 2 >= middle) == right)
        lines = part.extract_text_lines(return_chars=False, x_tolerance_ratio=.16)
        for line in lines:
            if not re.search(r"=.+\(\d+\)$", line["text"]) or len(line["text"]) > 60:
                continue
            # Include stacked fractions and subscripts but leave adjacent prose editable.
            parts = [l for l in lines if line["top"] - 12 <= l["top"] <= line["bottom"] + 5
                     and (l is line or (l["x0"] >= line["x0"] - 3 and len(l["text"]) < 24))]
            x, y, r, b = objects_to_bbox(parts)
            yield x - 1, y - 1, r + 1, b + 1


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

    # A chart's grid may look like a merged table. Keep the outer plot and labels.
    for box in _figures(page, list(regions)):
        labels = [c for c in page.chars if not c["upright"] and box[0] <= c["x0"] <= box[2]
                  and box[1] - 10 <= c["top"] < box[1]]
        if labels:
            box = (box[0], min(c["top"] for c in labels), box[2], box[3])
        snapshots = [s for s in snapshots if get_bbox_overlap(s, box) != s]
        if not any(get_bbox_overlap(s, box) for s in snapshots):
            snapshots.append(box)
    middle = page.bbox[0] + page.width / 2
    start = _column_start(page, middle)
    if start is not None:
        for box in _technical_regions(page, middle):
            if not any(get_bbox_overlap(box, b) for b in [*regions, *snapshots]):
                snapshots.append(box)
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
    if start is not None and not any(box[0] < middle - 4 and box[2] > middle + 4 for box in regions):
        def column(x: float, top: float) -> int:
            return 0 if top < start - 3 else 1 if x < middle else 2

        result = []
        for index in range(3):
            part = text.filter(lambda c, i=index: column((c["x0"] + c["x1"]) / 2, c["top"]) == i)
            items = [(box[1], box[0], block) for box, block in regions.items()
                     if column((box[0] + box[2]) / 2, box[1]) == index]
            result.extend(_ordered_blocks(part.extract_text_lines(return_chars=False, x_tolerance_ratio=.16,
                                                                  y_tolerance=5.5),
                                          items, columns=True))
        return result
    items = [(box[1], box[0], block) for box, block in regions.items()]
    return _ordered_blocks(text.extract_text_lines(return_chars=False), items)


def _ordered_blocks(lines: list[dict], items: list[tuple[float, float, dict]], *, columns: bool = False) -> list[dict]:
    last_bottom = None
    for line in lines:
        gap = last_bottom is not None and line["top"] - last_bottom > 6
        block = {"kind": "line", "text": line["text"], "gap": gap}
        if columns:
            block["column"] = True
        items.append((line["top"], line["x0"], block))
        last_bottom = line["bottom"]
    return [item[2] for item in sorted(items, key=lambda item: item[:2])]


def _place_floats(blocks: list[dict]) -> list[dict]:
    """Keep a column break with a floating illustration from splitting a sentence in two."""
    result = []
    i = 0
    while i < len(blocks):
        end = i
        item = blocks[i]
        if (item["kind"] == "figure" and i + 1 < len(blocks) and blocks[i + 1].get("column")
                and re.match(r"^Fig(?:ure)?\.?\s+\d+", blocks[i + 1]["text"], re.I)):
            end = i + 2
            while (end < len(blocks) and blocks[end].get("column") and not blocks[end]["gap"]
                   and not blocks[end - 1]["text"].endswith((".", "!", "?"))):
                end += 1
            caption = " ".join(b["text"] for b in blocks[i + 1:end])
            visual = [item, {"kind": "caption", "text": caption}]
        elif (item.get("column") and re.fullmatch(r"TABLE (?:[IVX]+|\d+)", item["text"])
              and i + 2 < len(blocks) and blocks[i + 1].get("column") and blocks[i + 2]["kind"] == "figure"):
            end = i + 3
            visual = [{"kind": "caption", "text": item["text"] + ". " + blocks[i + 1]["text"]}, blocks[i + 2]]
        else:
            result.append(item)
            i += 1
            continue
        if (result and result[-1].get("column") and not result[-1]["text"].endswith((".", "!", "?", ":"))
                and end < len(blocks) and blocks[end].get("column")
                and re.match(r"^[a-z–—]", blocks[end]["text"])):
            stop = end
            while stop < len(blocks) and blocks[stop].get("column"):
                stop += 1
                if blocks[stop - 1]["text"].endswith((".", "!", "?")):
                    result.extend([{**blocks[end], "gap": False}, *blocks[end + 1:stop]])
                    end = stop
                    break
                if stop < len(blocks) and blocks[stop].get("gap"):
                    break
        result.extend(visual)
        i = end
    return result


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
    return _place_floats(blocks) if any(b["kind"] != "line" or b.get("column") for b in blocks) else []
