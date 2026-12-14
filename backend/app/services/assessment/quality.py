"""Versioned, evidence-based checks independent of the indicator engine."""

import re
from collections import Counter

from app.agents.review import CHECKLISTS
from app.services.quality.metrics import (
    CITATION_MARK,
    REDUNDANT_PHRASES,
    STRONG_CLAIMS,
    VARIANT_PAIRS,
    analyze_text,
    words,
)

VERSION = "academic-checklist-1"
DIMENSIONS = {
    "language": "Language and readability",
    "structure": "Structure and coherence",
    "evidence": "Research and evidence quality",
    "methodology": "Methodology and reproducibility",
    "citations": "Citation integrity",
    "technical": "Technical consistency",
    "submission": "Submission readiness",
}
DEFAULT_RUBRIC = {
    "version": VERSION,
    "weights": {key: 1.0 for key in DIMENSIONS},
    "minimum_dimensions": 4,
    "formula": "Dimension = 100 * met / assessed checks. Overall = sum(score * weight) / sum(assessed weights).",
    "limitations": "Checklist coverage, not scientific truth or acceptance likelihood. Not assessed is never zero.",
}


def assess_quality(text: str, segments: list[dict], context: dict, configuration: dict, rubric: dict) -> dict:
    findings: list[dict] = []
    dimensions = {
        key: {
            "key": key,
            "label": label,
            "status": "not_assessed",
            "score": None,
            "checks": [],
            "reason": "Requires domain-expert review or additional source evidence.",
        }
        for key, label in DIMENSIONS.items()
    }
    prose = "\n\n".join(text[s["start"] : s["end"]] for s in segments)
    n = len(words(prose))

    def finding(category, message, suggestion, seg=None, evidence="", method="deterministic", severity="minor"):
        start = seg["start"] if seg else None
        end = seg["end"] if seg else None
        if seg and evidence and (at := text[seg["start"] : seg["end"]].lower().find(evidence.lower())) >= 0:
            start, end = seg["start"] + at, seg["start"] + at + len(evidence)
        findings.append(
            {
                "id": f"f{len(findings) + 1}",
                "category": category,
                "severity": severity,
                "segment_id": seg["id"] if seg else None,
                "start": start,
                "end": end,
                "page": seg["page"] if seg else None,
                "message": message,
                "evidence": evidence,
                "suggestion": suggestion,
                "method": method,
            }
        )

    def score(key, checks, limitation):
        if not checks:
            return
        dimensions[key].update(
            status="assessed",
            score=round(100 * sum(c["met"] for c in checks) / len(checks), 1),
            checks=checks,
            reason=limitation,
        )

    def check(criterion, met, evidence):
        return {"criterion": criterion, "met": bool(met), "evidence": evidence}

    english = configuration["language"] == "en"
    letters = [c for c in prose if c.isalpha()]
    english = english and (not letters or sum(c.isascii() for c in letters) / len(letters) >= 0.8)
    metrics = analyze_text(prose).metrics if english else {"word_count": n}
    if english and n >= 100:
        long_sentences = []
        for seg in segments:
            for loc in seg["sentences"]:
                sentence = text[loc["start"] : loc["end"]]
                if len(words(sentence)) > 40:
                    long_sentences.append(loc)
                    finding(
                        "language",
                        "Sentence exceeds 40 words.",
                        "Review clause structure; split only if it improves meaning.",
                        seg,
                        sentence,
                    )
            low = text[seg["start"] : seg["end"]].lower()
            for phrase, alternative in REDUNDANT_PHRASES.items():
                if phrase in low:
                    finding(
                        "language",
                        "Potentially redundant expression.",
                        f"Review in context; consider {alternative}.",
                        seg,
                        phrase,
                    )
        score(
            "language",
            [
                check("No sentence over 40 words", not long_sentences, f"{len(long_sentences)} long sentences"),
                check(
                    "No listed redundancy expressions",
                    not any(
                        f["category"] == "language" and f["message"] == "Potentially redundant expression."
                        for f in findings
                    ),
                    "Exact phrase matching; normal academic vocabulary is not an authorship signal.",
                ),
            ],
            "Surface clarity checks only; grammar, spelling and academic tone require editorial review.",
        )
        mixed = []
        for left, right in VARIANT_PAIRS:
            if left in prose.lower() and right in prose.lower():
                mixed.append(f"{left} / {right}")
                seg = next(s for s in segments if left in text[s["start"] : s["end"]].lower())
                finding(
                    "technical",
                    "Mixed terminology variants.",
                    "Check whether one convention is appropriate.",
                    seg,
                    left,
                )
        score(
            "technical",
            [
                check(
                    "Consistent known terminology variants",
                    not mixed,
                    ", ".join(mixed) or "No mixed variants in the documented pair list.",
                )
            ],
            "Terminology spelling only. Formulas, units, algorithms and contradictions require an expert.",
        )

    required = configuration.get("required_sections", [])
    headings = context.get("headings", [])
    if required:
        checks = []
        for heading in required:
            found = any(heading.casefold() in h.casefold() for h in headings)
            checks.append(
                check(f"Required section: {heading}", found, "Extracted heading list: " + ", ".join(headings))
            )
            if not found:
                finding(
                    "structure",
                    f'Required heading "{heading}" not found.',
                    "Confirm the extraction or add the section if required by your venue.",
                    severity="major",
                )
        score("structure", checks, "Heading presence only, not logical coherence or objectives/results alignment.")
    maximum = configuration.get("max_words")
    if maximum and english:
        count = len(words(text))
        score(
            "submission",
            [check("User-specified maximum word count", count <= maximum, f"{count} / {maximum} words")],
            "Only the supplied word limit is checked. Page layout, style and declarations are not verified.",
        )
        if count > maximum:
            finding(
                "submission",
                "Document exceeds the supplied word limit.",
                "Review venue counting rules before shortening the manuscript.",
                evidence=f"{count} > {maximum}",
            )

    refs = context.get("references", [])
    keys = {r.get("cite_key") for r in refs}
    duplicates = [doi for doi, count in Counter(r["doi"].lower() for r in refs if r.get("doi")).items() if count > 1]
    markers = re.findall(r"\[@([^\]]+)\]", prose)
    missing = sorted({k.strip().lstrip("@") for group in markers for k in group.split(",")} - keys)
    citation_checks = []
    if refs:
        citation_checks.append(check("No duplicate DOI entries", not duplicates, ", ".join(duplicates) or "None found"))
    if markers:
        citation_checks.append(
            check(
                "All keyed citations map to supplied references",
                not missing,
                ", ".join(missing) or "All supplied keys found",
            )
        )
    metadata = [r for r in refs if r.get("verification_status") in ("verified", "mismatch", "not_found", "suspicious")]
    if metadata:
        citation_checks.append(
            check(
                "Previously checked reference metadata matches",
                all(r["verification_status"] == "verified" for r in metadata),
                f"{len(metadata)} references have recorded metadata checks; others are not assessed",
            )
        )
    score(
        "citations",
        citation_checks,
        "Metadata/citation consistency only. A valid DOI or citation marker does not establish claim support.",
    )
    if missing:
        finding(
            "citations",
            "Citations have no supplied reference entry.",
            "Add or correct references after review.",
            evidence=", ".join(missing),
            severity="major",
        )
    if duplicates:
        finding(
            "citations",
            "Duplicate reference DOI.",
            "Review duplicates; original entries were not modified.",
            evidence=", ".join(duplicates),
        )

    # A saved evidence record is usable only when its claim occurs in this exact version.
    claims = [c for c in context.get("claims", []) if c.get("claim_text") and c["claim_text"] in text]
    inspected = [c for c in claims if c.get("source_passage") and c.get("locator")]
    for seg in segments:
        for loc in seg["sentences"]:
            sentence = text[loc["start"] : loc["end"]]
            if english and STRONG_CLAIMS.search(sentence) and not CITATION_MARK.search(sentence):
                finding(
                    "evidence",
                    "Strong claim without an adjacent citation marker.",
                    "Check supporting data or sources. A missing marker alone does not prove an unsupported claim.",
                    seg,
                    sentence,
                    method="human_review",
                )
    dimensions["evidence"]["reason"] = (
        f"{len(inspected)} matching saved claim records contain a source passage and locator. "
        "No new entailment check performed; a domain expert must review evidence relevance and research-gap reasoning."
    )
    dimensions["methodology"]["review_checklist"] = [text for _, text in CHECKLISTS["methodology"]]
    dimensions["technical"]["review_checklist"] = [text for _, text in CHECKLISTS["technical"]]
    for d in dimensions.values():
        if d["status"] == "not_assessed":
            finding(d["key"], f"{d['label']}: Not assessed.", d["reason"], method="human_review", severity="info")
    assessed = [d for d in dimensions.values() if d["score"] is not None and rubric["weights"][d["key"]] > 0]
    total = sum(rubric["weights"][d["key"]] for d in assessed)
    overall = (
        round(sum(d["score"] * rubric["weights"][d["key"]] for d in assessed) / total, 1)
        if len(assessed) >= rubric["minimum_dimensions"] and total
        else None
    )
    return {
        "engine": "quality",
        "status": "completed",
        "rubric": rubric,
        "overall_score": overall,
        "assessed_dimensions": len(assessed),
        "dimensions": list(dimensions.values()),
        "findings": findings,
        "metrics": metrics,
        "references": [{**r, "claim_support": "not_verified_by_this_assessment"} for r in refs],
        "evidence_records": inspected,
        "limitations": [
            "Automated checklist scores do not establish scientific truth, originality, or submission acceptance.",
            "No authorship indicator contributes to quality scores. No document text was changed.",
            "Full-text claim verification, statistical validity and venue formatting require additional review.",
        ],
    }
