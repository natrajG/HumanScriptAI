"""Immutable manuscript placements use a version ID; cross-references use the logical asset ID."""

import io
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from botocore.exceptions import ClientError
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ManuscriptAsset, ResearchSection
from app.services import storage
from app.services.section_tree import MANUAL_LISTS

PLACEMENT = re.compile(r'<figure data-asset="([a-f0-9-]+)">')
XREF = re.compile(r' data-xref="([a-f0-9-]+)"')
MAX_UPLOAD = 5 * 1024 * 1024


class DiagramStep(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=36)
    shape: Literal["box", "rounded", "oval"]
    arrow: Literal["forward", "reverse", "both", "none"]


class Diagram(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: list[DiagramStep] = Field(min_length=2, max_length=6)
    layout: Literal["horizontal", "vertical"]
    ratio: Literal["16:9", "4:3", "1:1"]
    theme: Literal["blue", "green", "mono"]

    @model_validator(mode="after")
    def validate_steps(self):
        if any(not step.label.isprintable() for step in self.steps) or self.steps[-1].arrow != "none":
            raise ValueError("Use single-line labels and no outgoing arrow on the last step")
        return self


class AssetDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    caption: str = Field(min_length=1, max_length=500)
    alt: str = Field(min_length=1, max_length=1000)
    origin: str = Field(min_length=1, max_length=300)
    attribution: str = Field(default="", max_length=500)
    permission: str = Field(default="", max_length=500)
    disclosure: str = Field(default="", max_length=500)
    approved: bool = False
    diagram: Diagram | None = None
    rows: list[list[str]] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def validate_contents(self):
        if self.diagram and (self.rows or not self.approved):
            raise ValueError("Verify the diagram labels and relationships before saving it as a figure")
        if self.rows:
            width = len(self.rows[0])
            if len(self.rows) < 2 or not 1 <= width <= 6 or any(len(row) != width for row in self.rows):
                raise ValueError("Use a header and data rows with the same 1–6 columns")
            if not all(self.rows[0]) or any(len(cell) > 120 for row in self.rows for cell in row):
                raise ValueError("Provide column headings and limit cells to 120 characters")
        values = [self.caption, self.alt, self.origin, self.attribution, self.permission, self.disclosure]
        if any(not value.isprintable() for value in values + [cell for row in self.rows for cell in row]):
            raise ValueError("Use single-line text without control characters")
        return self


class AssetInput(AssetDetails):
    kind: Literal["figure", "table"]
    previous_id: UUID | None = None


def normalize_image(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as original:
            if original.width * original.height > 8_000_000 or getattr(original, "is_animated", False):
                raise ValueError("Use a still image up to 8 megapixels")
            image = ImageOps.exif_transpose(original).convert("RGBA")
            image.info.clear()
            out = io.BytesIO()
            image.save(out, format="PNG")
    except (OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Use a valid PNG or JPEG image") from exc
    if out.tell() > 12 * 1024 * 1024:
        raise ValueError("Normalized image exceeds 12 MB; reduce its resolution")
    return out.getvalue()


async def read_image(key: str) -> bytes | None:
    try:
        return await storage.get_bytes(key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404", "NotFound"):
            raise
    except FileNotFoundError:
        return None
    return None


async def validate_placements(db: AsyncSession, section: ResearchSection, html: str) -> None:
    versions, targets = PLACEMENT.findall(html), set(XREF.findall(html))
    if not versions and not targets:
        return
    if versions and section.key in (*MANUAL_LISTS, "keywords", "abstract", "references"):
        raise ValueError("Place figures and tables in manuscript sections, not the abstract, lists or references")
    project = ManuscriptAsset.project_id == section.project_id
    if targets:
        found = await db.scalars(select(ManuscriptAsset.asset_id).where(
            project, ManuscriptAsset.asset_id.in_([UUID(t) for t in targets])))
        if set(map(str, found)) != targets:
            raise ValueError("Unknown cross-reference in this project")
    if not versions:
        return
    rows = await db.scalars(select(ManuscriptAsset).where(
        project, ManuscriptAsset.id.in_([UUID(v) for v in versions])))
    logical = {row.asset_id for row in rows}
    if len(logical) != len(versions):
        raise ValueError("Unknown or repeated placement. Use a cross-reference for a second mention.")
    siblings = await db.scalars(select(ManuscriptAsset.id).where(project, ManuscriptAsset.asset_id.in_(logical)))
    other = await db.scalars(select(ResearchSection.content_html).where(
        ResearchSection.project_id == section.project_id, ResearchSection.id != section.id,
        ResearchSection.content_html.contains("data-asset=")))
    occupied = {v for text in other for v in PLACEMENT.findall(text)}
    if occupied.intersection(map(str, siblings)):
        raise ValueError("This item is already placed in another section. Use a cross-reference instead.")


@dataclass
class Visual:
    asset_id: str
    kind: str
    details: AssetDetails
    image: bytes | None = None

    def legend(self, label: str) -> str:
        info = self.details
        return " ".join(filter(None, [f"{label}: {info.caption}", info.attribution, info.disclosure]))


def labels_for(versions: Iterable[str], visuals: dict[str, Visual]) -> dict[str, str]:
    counts = Counter()
    labels = {}
    for version in versions:
        item = visuals.get(version)
        if item and item.asset_id not in labels:
            counts[item.kind] += 1
            labels[item.asset_id] = f"{item.kind.title()} {counts[item.kind]}"
    return labels


async def load_visuals(db: AsyncSession, project_id: UUID, versions: set[str]) -> dict[str, Visual]:
    if not versions:
        return {}
    rows = await db.scalars(select(ManuscriptAsset).where(
        ManuscriptAsset.project_id == project_id, ManuscriptAsset.id.in_([UUID(v) for v in versions])))
    result = {}
    for row in rows:
        image = await read_image(row.storage_key) if row.storage_key else None
        result[str(row.id)] = Visual(str(row.asset_id), row.kind, AssetDetails.model_validate(row.details), image)
    return result
