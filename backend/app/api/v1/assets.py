import asyncio
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.coverage import ordered_sections
from app.core.db import get_db
from app.core.deps import audit, current_user, load_project
from app.models import ManuscriptAsset, ResearchProject, User
from app.services import storage
from app.services.assets import (
    MAX_UPLOAD,
    PLACEMENT,
    AssetDetails,
    AssetInput,
    Visual,
    labels_for,
    normalize_image,
    read_image,
)

router = APIRouter(prefix="/projects/{project_id}/assets", tags=["manuscript assets"])


def public(row: ManuscriptAsset) -> dict:
    return {"id": row.id, "asset_id": row.asset_id, "version": row.version, "kind": row.kind,
            "created_at": row.created_at, **row.details}


@router.get("")
async def list_assets(project_id: UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = await load_project(db, project_id, user)
    rows = list(await db.scalars(select(ManuscriptAsset).where(
        ManuscriptAsset.project_id == project_id).order_by(ManuscriptAsset.created_at.desc(), ManuscriptAsset.id)))
    if not rows:
        return []
    entries = await ordered_sections(db, project)
    placements = {v: e.section.id for e in entries for v in PLACEMENT.findall(e.section.content_html)}
    visuals = {str(r.id): Visual(str(r.asset_id), r.kind, AssetDetails.model_validate(r.details)) for r in rows}
    labels = labels_for(placements, visuals)
    return [{**public(r), "section_id": placements.get(str(r.id)), "label": labels.get(str(r.asset_id))}
            for r in rows]


@router.get("/{version_id}/image")
async def image(project_id: UUID, version_id: UUID, user: User = Depends(current_user),
                db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    row = await db.get(ManuscriptAsset, version_id)
    if not row or row.project_id != project_id or not row.storage_key:
        raise HTTPException(404, "Figure not found")
    data = await read_image(row.storage_key)
    if not data:
        raise HTTPException(404, "Figure file is missing")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("", status_code=201)
async def create_asset(project_id: UUID, request: Request, metadata: str = Form(...),
                       file: UploadFile | None = File(None), user: User = Depends(current_user),
                       db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user, "editor")
    try:
        body = AssetInput.model_validate_json(metadata)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]["msg"]) from exc
    if (body.kind == "table") != bool(body.rows) or (body.kind == "table" and file):
        raise HTTPException(422, "Tables require rows only; figures require an image")
    if body.diagram and not file:
        raise HTTPException(422, "Provide the rendered image for this diagram version")
    data = None
    if file:
        raw = await file.read(MAX_UPLOAD + 1)
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, "Use a PNG or JPEG up to 5 MB")
        try:
            data = await asyncio.to_thread(normalize_image, raw)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    asset_id, version, key = uuid4(), 1, None
    if body.previous_id:
        await db.scalar(select(ResearchProject.id).where(ResearchProject.id == project_id).with_for_update())
        previous = await db.get(ManuscriptAsset, body.previous_id)
        if not previous or previous.project_id != project_id or previous.kind != body.kind:
            raise HTTPException(404, "Asset version not found")
        if bool(previous.details.get("diagram")) != bool(body.diagram):
            raise HTTPException(422, "Keep the original figure type when revising a diagram or upload")
        asset_id, version, key = previous.asset_id, previous.version + 1, previous.storage_key
        if await db.scalar(select(ManuscriptAsset.id).where(
                ManuscriptAsset.asset_id == asset_id, ManuscriptAsset.version >= version)):
            raise HTTPException(409, "A newer version exists. Refresh and edit the latest version.")
    version_id = uuid4()
    if data:
        key = f"assets/{project_id}/{version_id}.png"
    if body.kind == "figure" and not key:
        raise HTTPException(422, "Select an image for the new figure")
    row = ManuscriptAsset(id=version_id, project_id=project_id, asset_id=asset_id, version=version,
                          kind=body.kind, details=body.model_dump(exclude={"kind", "previous_id"}),
                          storage_key=key, created_by=user.id)
    db.add(row)
    await audit(db, request, user.id, "asset.create", "manuscript_asset", str(version_id), version=version)
    await db.flush()
    if data:
        await storage.put_bytes(key, data, "image/png")
    try:
        await db.commit()
    except SQLAlchemyError:
        if data:
            await storage.delete(key)
        raise
    await db.refresh(row)
    return {**public(row), "section_id": None, "label": None}
