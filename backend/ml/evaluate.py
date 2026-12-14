"""Binary held-out metrics with intervals and conservative release gates."""

import math
from collections import defaultdict


def wilson(successes: int, n: int) -> list[float] | None:
    if not n:
        return None
    z, p = 1.96, successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [max(0, center - half), min(1, center + half)]


def metrics(labels: list[int], probabilities: list[float], threshold: float = 0.5) -> dict:
    if not labels or len(labels) != len(probabilities):
        raise ValueError("Matching nonempty labels and predictions required")
    if any(y not in (0, 1) for y in labels) or any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities):
        raise ValueError("Labels must be binary; probabilities must be finite and bounded")
    tp = sum(y == 1 and p >= threshold for y, p in zip(labels, probabilities, strict=True))
    fp = sum(y == 0 and p >= threshold for y, p in zip(labels, probabilities, strict=True))
    fn = sum(y == 1 and p < threshold for y, p in zip(labels, probabilities, strict=True))
    tn = len(labels) - tp - fp - fn
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    positive = [p for y, p in zip(labels, probabilities, strict=True) if y]
    negative = [p for y, p in zip(labels, probabilities, strict=True) if not y]
    auc = (
        (sum((a > b) + 0.5 * (a == b) for a in positive for b in negative) / (len(positive) * len(negative)))
        if positive and negative
        else None
    )
    # Average precision integrates the stepwise precision-recall curve, grouping tied predictions.
    by_score = defaultdict(list)
    for y, p in zip(labels, probabilities, strict=True):
        by_score[p].append(y)
    seen, seen_positive, ap = 0, 0, 0.0
    for score in sorted(by_score, reverse=True):
        group = by_score[score]
        hits = sum(group)
        seen, seen_positive = seen + len(group), seen_positive + hits
        if positive:
            ap += hits / len(positive) * seen_positive / seen
    bins = defaultdict(list)
    for y, p in zip(labels, probabilities, strict=True):
        bins[min(9, int(p * 10))].append((y, p))
    ece = sum(
        abs(sum(y for y, _ in b) / len(b) - sum(p for _, p in b) / len(b)) * len(b) / len(labels) for b in bins.values()
    )
    return {
        "n": len(labels),
        "human_n": len(negative),
        "ai_n": len(positive),
        "precision": precision,
        "recall": recall,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        "auroc": auc,
        "auprc_average_precision": ap if positive else None,
        "false_positive_rate": fp / (fp + tn) if fp + tn else None,
        "false_negative_rate": fn / (fn + tp) if fn + tp else None,
        "brier": sum((p - y) ** 2 for y, p in zip(labels, probabilities, strict=True)) / len(labels),
        "ece_10_bins": ece,
        "threshold": threshold,
        "confidence_intervals_95": {
            "precision": wilson(tp, tp + fp),
            "recall": wilson(tp, tp + fn),
            "false_positive_rate": wilson(fp, fp + tn),
            "false_negative_rate": wilson(fn, fn + tp),
        },
    }


def evaluation(rows: list[dict], predictions: list[float], train_families: set[str], threshold: float) -> dict:
    if len(rows) != len(predictions):
        raise ValueError("Prediction count mismatch")
    binary = [(r, p) for r, p in zip(rows, predictions, strict=True) if r["label"] in ("human", "ai")]
    if not binary:
        raise ValueError("Held-out evaluation needs human and AI-labelled examples")
    overall = metrics([int(r["label"] == "ai") for r, _ in binary], [p for _, p in binary], threshold)
    grouped = {}
    for field in ("domain", "proficiency_group", "model_family", "length"):
        buckets = defaultdict(list)
        for row, p in binary:
            key = row[field] if field != "length" else ("short" if len(row["text"].split()) < 500 else "long")
            buckets[key or "unspecified"].append((row, p))
        grouped[field] = {
            key: metrics([int(r["label"] == "ai") for r, _ in items], [p for _, p in items], threshold)
            for key, items in buckets.items()
        }
    mixed = [(r, p) for r, p in zip(rows, predictions, strict=True) if r["label"] in ("human_edited_ai", "mixed")]
    heldout = [(r, p) for r, p in binary if r["label"] == "human" or r["model_family"] not in train_families]
    ood = (
        metrics([int(r["label"] == "ai") for r, _ in heldout], [p for _, p in heldout], threshold) if heldout else None
    )
    reasons = []
    if overall["human_n"] < 500 or overall["ai_n"] < 500:
        reasons.append("Need at least 500 human and 500 AI held-out examples.")
    fpr_ci = overall["confidence_intervals_95"]["false_positive_rate"]
    if not fpr_ci or fpr_ci[1] > 0.01:
        reasons.append("Upper 95% false-positive-rate bound exceeds 1%.")
    if overall["recall"] is None or overall["recall"] < 0.5 or overall["ece_10_bins"] > 0.05:
        reasons.append("Recall/calibration gate not met.")
    if not ood or ood["ai_n"] < 100 or (ood["recall"] or 0) < 0.5:
        reasons.append("Insufficient unseen-model-family evaluation.")
    for axis in ("domain", "proficiency_group", "length"):
        groups = grouped[axis]
        if len(groups) < 2 or any(
            v["human_n"] < 100
            or not v["confidence_intervals_95"]["false_positive_rate"]
            or v["confidence_intervals_95"]["false_positive_rate"][1] > 0.05
            for v in groups.values()
        ):
            reasons.append(f"Insufficient or failed {axis} subgroup false-positive evidence.")
    if len(mixed) < 100:
        reasons.append("Insufficient edited/mixed-text evaluation.")
    return {
        "overall": overall,
        "subgroups": grouped,
        "unseen_model_families": ood,
        "edited_mixed": {
            "n": len(mixed),
            "mean_score": sum(p for _, p in mixed) / len(mixed) if mixed else None,
            "interpretation": "Descriptive scores only; mixed authorship has no binary ground truth.",
        },
        "release_gate_passed": not reasons,
        "blocked_reasons": reasons,
        "automatic_promotion": False,
        "limitations": "Lawful provenance is declarative and requires human audit. Metrics do not establish "
        "representativeness. Confidence intervals above cover rates, not AUROC/F1/calibration.",
    }
