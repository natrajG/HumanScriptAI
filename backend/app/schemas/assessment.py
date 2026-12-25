import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.assessment.quality import DIMENSIONS

Engine = Literal["indicators", "quality", "similarity"]


class ComparisonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[uuid.UUID] = Field(max_length=10)
    permission_confirmed: bool = False
    include_quotations: bool = False
    include_references: bool = False

    @model_validator(mode="after")
    def validate_selection(self):
        if len(set(self.document_ids)) != len(self.document_ids):
            raise ValueError("Select each comparison document only once")
        if self.document_ids and not self.permission_confirmed:
            raise ValueError("Confirm permission to compare the selected full texts")
        return self


class SnapshotIn(BaseModel):
    project_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    version_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    rewrite_id: str | None = Field(default=None, max_length=64, pattern=r"^[a-f0-9]+$")
    text: str | None = Field(default=None, min_length=1, max_length=200_000)
    title: str = Field(default="Document assessment", min_length=1, max_length=500)

    @model_validator(mode="after")
    def one_source(self):
        sources = sum(v is not None for v in (self.text, self.section_id, self.document_id, self.rewrite_id))
        if sources > 1 or (sources == 0 and not self.project_id):
            raise ValueError("Supply one source or a project manuscript")
        if self.version_id and not self.section_id:
            raise ValueError("A saved version requires a section")
        return self


class AssessmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_key: uuid.UUID | None = None
    engines: list[Engine] = Field(default_factory=lambda: ["indicators", "quality"], min_length=1, max_length=3)
    comparison: ComparisonIn | None = None
    excluded_segments: list[str] = Field(default_factory=list, max_length=5000)
    language: str = Field(default="en", min_length=2, max_length=20)
    domain: str = Field(default="unspecified", max_length=200)
    document_type: str = Field(default="academic paper", max_length=100)
    required_sections: list[str] = Field(default_factory=list, max_length=30)
    max_words: int | None = Field(default=None, ge=1, le=100_000)
    rubric_version: str | None = Field(default=None, max_length=80)
    extraction_confirmed: Literal[True]

    @model_validator(mode="after")
    def bounded_headings(self):
        if any(not h.strip() or len(h) > 100 for h in self.required_sections):
            raise ValueError("Required section names must be 1-100 characters")
        if len(set(self.engines)) != len(self.engines):
            raise ValueError("Duplicate engine")
        if ("similarity" in self.engines) != (self.comparison is not None):
            raise ValueError("Supply comparison options only for local similarity")
        return self


class FeedbackIn(BaseModel):
    finding_id: str = Field(min_length=1, max_length=80)
    verdict: Literal["helpful", "incorrect", "unclear"]
    comment: str = Field(default="", max_length=1000)


class RubricIn(BaseModel):
    version: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    weights: dict[str, float]
    minimum_dimensions: int = Field(default=4, ge=4, le=7)

    @model_validator(mode="after")
    def valid_weights(self):
        import math

        if set(self.weights) != set(DIMENSIONS):
            raise ValueError("Supply every documented quality dimension")
        if any(not math.isfinite(v) or not 0 <= v <= 10 for v in self.weights.values()):
            raise ValueError("Weights must be finite values from 0 to 10")
        if sum(v > 0 for v in self.weights.values()) < self.minimum_dimensions:
            raise ValueError("Too few positive weights for the coverage gate")
        return self
