import random
import string

import pytest

from ml.dataset import assert_no_leakage, grouped_split, validate
from ml.evaluate import metrics
from ml.pipeline import train


def record(i, label="human"):
    rng = random.Random(i)
    # Synthetic plumbing fixture, explicitly not a human-authorship dataset.
    text = " ".join("".join(rng.choices(string.ascii_lowercase, k=8)) for _ in range(80))
    return {
        "id": str(i),
        "text": text,
        "source_document": f"fixture-{i}",
        "author_group": "",
        "derivative_group": f"fixture-{i}",
        "source": "synthetic unit test fixture",
        "license": "repository test fixture",
        "legal_basis": "generated solely for software testing",
        "collection_date": "2026-01-01",
        "label": label,
        "label_method": "documented_human_provenance" if label == "human" else "recorded_generation",
        "transformations": [],
        "domain": "synthetic",
        "proficiency_group": "unknown",
        "model_family": "" if label == "human" else "synthetic-fixture",
        "model_version": "" if label == "human" else "v1",
        "private": False,
        "training_consent": False,
        "withdrawn": False,
    }


def test_provenance_consent_withdrawal():
    row = record(1)
    validate([row])
    for bad in (
        {**row, "license": ""},
        {**row, "private": True},
        {**row, "withdrawn": True},
        {**row, "label_method": "vendor_score"},
    ):
        with pytest.raises(ValueError):
            validate([bad])


def test_group_splits_reproducible_and_leakage_blocked():
    rows = [record(i) for i in range(40)]
    rows[1]["author_group"] = rows[2]["author_group"] = "pseudonymous-group"
    rows[3]["text"] = rows[4]["text"]
    a = grouped_split(rows)
    b = grouped_split(list(reversed(rows)))
    assert {r["id"]: r["split"] for r in a} == {r["id"]: r["split"] for r in b}
    assert a[1]["split"] == a[2]["split"] and a[3]["split"] == a[4]["split"]
    assert_no_leakage(a)
    a[3]["split"] = "test" if a[4]["split"] != "test" else "train"
    with pytest.raises(ValueError, match="Near-duplicate"):
        assert_no_leakage(a)


def test_metrics_calibration_and_uncertainty():
    result = metrics([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9])
    assert result["precision"] == 1 and result["recall"] == 1 and result["auroc"] == 1
    assert result["auprc_average_precision"] == 1
    assert result["brier"] == pytest.approx(0.025)
    assert result["confidence_intervals_95"]["false_positive_rate"][1] > 0.01
    with pytest.raises(ValueError):
        metrics([1], [float("nan")])
    ties = metrics([0, 1], [0.5, 0.5])
    assert ties["auroc"] == 0.5 and ties["auprc_average_precision"] == 0.5


def test_train_is_reproducible_and_small_corpus_cannot_release():
    rows = []
    for i in range(18):
        r = record(i, "human" if i % 2 == 0 else "ai")
        r["split"] = ("train", "validation", "test")[i // 6]
        rows.append(r)
    result = train(rows, "synthetic-plumbing-v1")
    assert result == train(rows, "synthetic-plumbing-v1")
    assert result["release_status"] == "research_only"
    assert result["calibration"]["validated_for_production"] is False
    assert not result["evaluation"]["release_gate_passed"]
    assert result["evaluation"]["blocked_reasons"]
