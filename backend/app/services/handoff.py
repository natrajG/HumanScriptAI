"""Freeze only the selected public material, never the internal review record."""

import io
import json
import re
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.coverage import digest
from app.models import ProjectComment
from app.services.export.exporters import EXPORTERS, PaperDoc, to_bibtex_file, to_markdown
from app.services.jobs import manuscript_snapshot

Decision = Literal["pending", "reviewed", "not_applicable"]


class Decisions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorship: Decision = "pending"
    permissions: Decision = "pending"
    ethics_approval: Decision = "pending"
    data_availability: Decision = "pending"
    funding: Decision = "pending"
    conflicts: Decision = "pending"
    ai_use: Decision = "pending"


class Supplement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,94}\.(txt|md|csv)$")
    text: str = Field(min_length=1, max_length=250_000)

    @field_validator("text")
    @classmethod
    def plain_text(cls, value: str) -> str:
        if len(value.encode()) > 250_000:
            raise ValueError("Supplements are limited to 250 KB per file")
        if not value.strip() or "\x00" in value or "%PDF-" in value[:1024]:
            raise ValueError("Only nonempty text supplements are allowed")
        return value


class PackageOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["docx", "pdf", "markdown", "latex"]
    anonymous: bool = False
    decisions: Decisions = Field(default_factory=Decisions)
    supplements: list[Supplement] = Field(default_factory=list, max_length=5)


class FreezeRequest(BaseModel):
    options: PackageOptions
    preview_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: Literal[True]


@dataclass
class Snapshot:
    doc: PaperDoc
    checks: dict
    revision: str
    open_comments: int


async def load_snapshot(db: AsyncSession, project_id: UUID) -> Snapshot:
    doc, checks = await manuscript_snapshot(db, project_id, handoff=True)
    comments = (await db.execute(select(ProjectComment.id, ProjectComment.updated_at).where(
        ProjectComment.project_id == project_id, ProjectComment.resolved.is_(False)
    ).order_by(ProjectComment.id))).all()
    state = [str(project_id), checks["revision"], checks["sections"], checks["review"], checks["judgment"],
             [asdict(a) for a in doc.authors], doc.ai_disclosure, [tuple(c) for c in comments],
             [(version, sha256(item.image).hexdigest() if item.image else None)
              for version, item in doc.placed.items()]]
    return Snapshot(doc, checks, digest(json.dumps(state, sort_keys=True, default=str)), len(comments))


@dataclass
class Package:
    doc: PaperDoc
    files: dict[str, str]
    checklist: dict
    token: str
    warnings: list[str]
    manuscript_name: str

    def preview(self) -> dict:
        contacts = []
        if self.checklist["format"] != "markdown" and self.doc.template.key != "thesis":
            contacts = [a.email for a in self.doc.authors if a.email]
        return {
            "preview_token": self.token, "checklist": self.checklist, "warnings": self.warnings,
            "manuscript": to_markdown(self.doc).decode(), "files": self.files,
            "manuscript_name": self.manuscript_name, "author_emails": contacts,
        }

    def archive(self, fmt: str, frozen_at: datetime) -> bytes:
        manuscript = EXPORTERS[fmt][0](self.doc)
        if self.checklist["anonymous"]:
            _check_anonymous_metadata(fmt, manuscript)
        checklist = {**self.checklist, "frozen_at": frozen_at.isoformat()}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(self.manuscript_name, manuscript)
            archive.writestr("checklist.json", json.dumps(checklist, indent=2, ensure_ascii=False))
            for name, text in self.files.items():
                archive.writestr(name, text)
        return buffer.getvalue()


def _check_anonymous_metadata(fmt: str, manuscript: bytes) -> None:
    if fmt == "docx":
        from docx import Document

        props = Document(io.BytesIO(manuscript)).core_properties
        if props.author not in ("", "python-docx") or props.last_modified_by:
            raise ValueError("Unexpected author metadata in anonymous Word file")
    elif fmt == "pdf":
        from pypdf import PdfReader

        metadata = PdfReader(io.BytesIO(manuscript)).metadata
        if metadata and metadata.author:
            raise ValueError("Unexpected author metadata in anonymous PDF")


def prepare_package(snapshot: Snapshot, options: PackageOptions) -> Package:
    doc, checks = snapshot.doc, snapshot.checks
    warnings = []
    if options.anonymous:
        sections = []
        omitted_parent = None
        for section in doc.sections:
            if omitted_parent and section.number and section.number.startswith(omitted_parent + "."):
                continue
            omitted_parent = None
            if section.key in {"thesis_acknowledgements", "thesis_biography", "thesis_submission", "thesis_rights"} or (
                re.fullmatch(r"\s*(?:[\d.]+\s+)?(?:acknowledge?ments?|author biograph(?:y|ies))\s*:?\s*",
                             section.title, re.I)
            ):
                omitted_parent = section.number
                continue
            sections.append(section)
        doc = replace(doc, authors=[], thesis_profile=None, sections=sections, warnings=[])
        if len(sections) != len(snapshot.doc.sections):
            warnings.append(f"Anonymous omissions: {len(snapshot.doc.sections) - len(sections)} section(s). "
                            "Check for numbering gaps and missing material.")
        warnings.append("Anonymous draft: author fields, title details and recognized acknowledgement pages "
                        "omitted. Inspect the title, body, self-citations, bibliography, supplements and file "
                        "metadata before sharing. Anonymity is not guaranteed.")
    else:
        warnings.append("Verify the byline: owners and editors are included, reviewers and viewers are not.")
    if doc.placed:
        warnings.append("Check image content, labels, alternative text, attribution, rights and disclosure manually.")
    files = {"references.bib": to_bibtex_file(doc).decode()}
    for i, supplement in enumerate(options.supplements, 1):
        name = f"file-{i}.{supplement.name.rsplit('.', 1)[1]}" if options.anonymous else f"{i}-{supplement.name}"
        files[f"support/{name}"] = supplement.text
    if options.anonymous:
        text = "\n".join([to_markdown(doc).decode(), *files.values()]).casefold()
        if any(value and value.casefold() in text for a in snapshot.doc.authors
               for value in (a.name, a.affiliation, a.email)):
            warnings.append("Possible author identity remains in the selected material. Inspect it before sharing.")

    issues = Counter(i["group"] for i in checks["issues"])
    judgment = checks["judgment"]
    review = checks["review"]
    checklist = {
        "revision": snapshot.revision, "format": options.format, "anonymous": options.anonymous,
        "layout": checks["layout"], "citation_style": checks["style"],
        "sections": [{"position": n, "version": s["version"], "coverage": s["coverage"],
                      "empty": not s["words"]} for n, s in enumerate(checks["sections"], 1)],
        "scope": "Checks cover the saved project before any anonymous omissions. Not a submission certificate.",
        "open_feedback": snapshot.open_comments, "issues_by_category": dict(issues),
        "broken_citations": checks["broken_citations"],
        "requirements": dict(Counter(r["status"] for r in checks["rules"])),
        "visuals": [{"label": doc.label(item.asset_id), "version_id": version,
                     "approved": item.details.approved, "permission_recorded": bool(item.details.permission),
                     "missing_file": item.kind == "figure" and not item.image}
                    for version, item in doc.placed.items()],
        "coverage": review["status"] if review else "not assessed",
        "coverage_stale": bool(review and review["stale"]),
        "skipped_or_outdated_sections": sum(s["coverage"] != "reviewed" for s in checks["sections"]),
        "scientific_review": judgment["outcome"] if judgment else "not recorded",
        "scientific_review_stale": bool(judgment and judgment["stale"]),
        "manual_decisions": options.decisions.model_dump(),
        "manual_checks": warnings + ["Verify institutional rules, statements, permissions and approvals manually. "
                                     "A reviewed item is not an approval or signature."],
    }
    token = digest(snapshot.revision + options.model_dump_json())
    return Package(doc, files, checklist, token, warnings + doc.export_warnings(options.format),
                   "manuscript." + EXPORTERS[options.format][1])
