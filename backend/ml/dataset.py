"""Provenance validation and deterministic, group-safe train/validation/test splits."""

import hashlib
import re
from collections import defaultdict
from datetime import date

LABELS = {"human", "ai", "human_edited_ai", "mixed"}
REQUIRED = {
    "id",
    "text",
    "source_document",
    "author_group",
    "derivative_group",
    "source",
    "license",
    "legal_basis",
    "collection_date",
    "label",
    "label_method",
    "transformations",
    "domain",
    "proficiency_group",
    "model_family",
    "model_version",
    "private",
    "training_consent",
    "withdrawn",
}


def _shingles(text):
    tokens = re.findall(r"\w+", text.casefold())
    return {tuple(tokens[i : i + 5]) for i in range(max(0, len(tokens) - 4))}


def validate(rows: list[dict]):
    if not rows or len(rows) > 5000:
        raise ValueError(
            "Dataset must contain 1-5000 records; larger datasets require an indexed deduplication pipeline"
        )
    ids = set()
    for row in rows:
        if REQUIRED - row.keys():
            raise ValueError(f"Missing provenance fields: {sorted(REQUIRED - row.keys())}")
        if not isinstance(row["id"], str) or row["id"] in ids:
            raise ValueError("Record IDs must be unique strings")
        ids.add(row["id"])
        if not isinstance(row["text"], str) or len(row["text"].split()) < 30 or len(row["text"]) > 200_000:
            raise ValueError("Each record requires 30+ words and no more than 200,000 characters")
        for key in (
            "source_document",
            "source",
            "license",
            "legal_basis",
            "label_method",
            "domain",
            "proficiency_group",
            "derivative_group",
        ):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError(f"Missing valid {key}")
        for key in ("private", "training_consent", "withdrawn"):
            if not isinstance(row[key], bool):
                raise ValueError(f"{key} must be a boolean")
        if row["withdrawn"] or (row["private"] and not row["training_consent"]):
            raise ValueError("Withdrawn or non-consented private data cannot enter model development")
        if row["label"] not in LABELS:
            raise ValueError("Unknown authorship label")
        if row["label_method"] not in {"documented_human_provenance", "recorded_generation", "documented_edit_history"}:
            raise ValueError("Vendor detector outputs are not ground truth")
        if row["label"] == "human" and row["label_method"] != "documented_human_provenance":
            raise ValueError("Human labels require documented human provenance")
        if row["label"] != "human" and (not row["model_family"] or not row["model_version"]):
            raise ValueError("AI-assisted provenance must name the originating model family and version")
        if not isinstance(row["transformations"], list):
            raise ValueError("Transformation history must be a list")
        date.fromisoformat(row["collection_date"])


def grouped_split(rows: list[dict], seed: str = "hsai-v1") -> list[dict]:
    validate(rows)
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[root(j)] = root(i)

    seen = {}
    shingles = []
    for i, row in enumerate(rows):
        for field in ("source_document", "author_group", "derivative_group"):
            if row[field]:
                key = (field, row[field])
                if key in seen:
                    union(i, seen[key])
                seen[key] = i
        sh = _shingles(row["text"])
        for j, other in enumerate(shingles):
            if sh and other and len(sh & other) / len(sh | other) >= 0.85:
                union(i, j)
        shingles.append(sh)
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[root(i)].append(row["id"])
    assignments = {}
    for group, members in groups.items():
        digest = hashlib.sha256((seed + "|" + "|".join(sorted(members))).encode()).hexdigest()
        number = int(digest[:8], 16) % 100
        assignments[group] = "train" if number < 70 else "validation" if number < 85 else "test"
    return [{**r, "split": assignments[root(i)], "split_seed": seed} for i, r in enumerate(rows)]


def assert_no_leakage(rows):
    validate(rows)
    groups = {}
    sh = []
    for row in rows:
        if row.get("split") not in ("train", "validation", "test"):
            raise ValueError("Every record needs an explicit train/validation/test split")
        for field in ("source_document", "author_group", "derivative_group"):
            if row[field]:
                key = (field, row[field])
                if key in groups and groups[key] != row["split"]:
                    raise ValueError(f"Split leakage through {field}")
                groups[key] = row["split"]
        current = _shingles(row["text"])
        for other, split in sh:
            if split != row["split"] and current and other and len(current & other) / len(current | other) >= 0.85:
                raise ValueError("Near-duplicate leakage across splits")
        sh.append((current, row["split"]))
