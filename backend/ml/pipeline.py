"""CPU-only feature baseline experiment; artifacts never auto-load in the application.

python -m ml.pipeline split corpus.jsonl split.jsonl
python -m ml.pipeline train split.jsonl experiment.json --dataset-version corpus-v1
"""

import argparse
import hashlib
import json
import math
from pathlib import Path

from app.services.assessment.indicators import VERSION, extract_features
from ml.dataset import assert_no_leakage, grouped_split
from ml.evaluate import evaluation


def sigmoid(value):
    return 1 / (1 + math.exp(-max(-35, min(35, value))))


def _fit(xs, ys, steps=600):
    weights = [0.0] * (len(xs[0]) + 1)
    for _ in range(steps):
        grads = [0.0] * len(weights)
        for x, y in zip(xs, ys, strict=True):
            features = [1.0, *x]
            prediction = sigmoid(sum(w * f for w, f in zip(weights, features, strict=True)))
            for i, f in enumerate(features):
                grads[i] += (prediction - y) * f
        weights = [
            w - 0.05 * (g / len(xs) + (0.001 * w if i else 0))
            for i, (w, g) in enumerate(zip(weights, grads, strict=True))
        ]
    return weights


def train(rows, dataset_version):
    assert_no_leakage(rows)
    partitions = {
        split: [r for r in rows if r["split"] == split and r["label"] in ("human", "ai")]
        for split in ("train", "validation", "test")
    }
    if any({r["label"] for r in part} != {"human", "ai"} for part in partitions.values()):
        raise ValueError("Each split requires both documented human and AI examples")
    names = sorted(extract_features(partitions["train"][0]["text"]))
    vectors = [[extract_features(r["text"])[name] for name in names] for r in partitions["train"]]
    means = [sum(x[i] for x in vectors) / len(vectors) for i in range(len(names))]
    scales = [
        max(0.001, math.sqrt(sum((x[i] - means[i]) ** 2 for x in vectors) / len(vectors))) for i in range(len(names))
    ]

    def vector(row):
        features = extract_features(row["text"])
        return [(features[name] - means[i]) / scales[i] for i, name in enumerate(names)]

    weights = _fit([vector(r) for r in partitions["train"]], [int(r["label"] == "ai") for r in partitions["train"]])

    def raw(row):
        return weights[0] + sum(w * x for w, x in zip(weights[1:], vector(row), strict=True))

    # Fit calibration only on validation; the final test split is used only below.
    calibration = _fit(
        [[raw(r)] for r in partitions["validation"]], [int(r["label"] == "ai") for r in partitions["validation"]]
    )

    def predict(row):
        return sigmoid(calibration[0] + calibration[1] * raw(row))

    human_validation = [predict(r) for r in partitions["validation"] if r["label"] == "human"]
    threshold = min(1.0, max(0.5, max(human_validation) + 0.000001))
    test = [r for r in rows if r["split"] == "test"]
    result = evaluation(
        test,
        [predict(r) for r in test],
        {r["model_family"] for r in partitions["train"] if r["label"] == "ai"},
        threshold,
    )
    manifest = [
        {k: v for k, v in r.items() if k != "text"} | {"content_hash": hashlib.sha256(r["text"].encode()).hexdigest()}
        for r in rows
    ]
    return {
        "model": "logistic-writing-feature-candidate",
        "feature_version": VERSION,
        "dataset_version": dataset_version,
        "dataset_manifest_hash": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
        "feature_names": names,
        "means": means,
        "scales": scales,
        "weights": weights,
        "calibration": {
            "method": "validation-only logistic calibration",
            "weights": calibration,
            "validated_for_production": False,
        },
        "threshold": threshold,
        "evaluation": result,
        "release_status": "research_only",
        "training_seed": "deterministic-zero-initialization",
        "split_counts": {k: len(v) for k, v in partitions.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("split", "train"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dataset-version", default="unversioned")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; use a new path to preserve experiment history")
    rows = [json.loads(line) for line in args.input.read_text().splitlines() if line.strip()]
    if args.action == "split":
        args.output.write_text("".join(json.dumps(r) + "\n" for r in grouped_split(rows)))
    else:
        if args.dataset_version == "unversioned":
            parser.error("Training requires --dataset-version")
        args.output.write_text(json.dumps(train(rows, args.dataset_version), indent=2))


if __name__ == "__main__":
    main()
