"""Uncalibrated, local descriptive baseline. Not an authorship classifier."""

import statistics
from collections import Counter
from typing import Protocol

from app.services.quality.metrics import mattr, sentences, words

VERSION = "writing-patterns-1"
LIMITATION = (
    "Experimental writing-pattern measurements, not proof of authorship. No representative independent "
    "evaluation or calibration is available. Human and AI-assisted writing can share these patterns. "
    "Do not use this report as sole evidence of misconduct, or as a GPTZero/Turnitin prediction."
)
MODEL_CARD = {
    "name": "Local descriptive writing-pattern baseline",
    "version": VERSION,
    "release_status": "experimental",
    "calibration": "not_validated",
    "evaluation_dataset": None,
    "authorship_classifier": False,
    "probability_available": False,
    "supported_languages": ["en"],
    "domain_validation": "none",
    "limitations": [LIMITATION],
    "features": {
        "sentence_length_cv": "Population standard deviation / mean of sentence word counts.",
        "lexical_diversity": "Moving-average type-token ratio, window 50.",
        "repeated_fourgram_share": "Repeated four-gram occurrences beyond first / all four-grams.",
        "repeated_opening_share": "Sentence first-two-word repeats beyond first / sentence count.",
    },
}


def extract_features(text: str) -> dict[str, float]:
    tokens = [t.lower() for t in words(text)]
    sents = [words(s) for s in sentences(text)]
    lengths = [len(s) for s in sents if s]
    grams = Counter(tuple(tokens[i : i + 4]) for i in range(max(0, len(tokens) - 3)))
    openings = Counter(tuple(w.lower() for w in s[:2]) for s in sents if len(s) >= 2)
    return {
        "sentence_length_cv": round(statistics.pstdev(lengths) / statistics.mean(lengths), 4) if lengths else 0,
        "lexical_diversity": round(mattr(tokens), 4),
        "repeated_fourgram_share": round(sum(v - 1 for v in grams.values()) / max(1, sum(grams.values())), 4),
        "repeated_opening_share": round(sum(v - 1 for v in openings.values()) / max(1, sum(openings.values())), 4),
    }


class Detector(Protocol):
    def assess(self, text: str, segments: list[dict], *, language: str, domain: str, document_type: str) -> dict: ...


class ExperimentalIndicator:
    def assess(self, text: str, segments: list[dict], *, language: str, domain: str, document_type: str) -> dict:
        prose = "\n\n".join(text[s["start"] : s["end"]] for s in segments)
        n = len(words(prose))
        latin = sum(c.isascii() and c.isalpha() for c in prose)
        letters = sum(c.isalpha() for c in prose)
        unsupported = language != "en" or (letters > 0 and latin / letters < 0.8)
        status = "unsupported_language" if unsupported else "insufficient_text" if n < 200 else "experimental"
        measured = []
        if status == "experimental":
            for s in segments:
                if s["word_count"] < 80:
                    continue
                measured.append(
                    {
                        "segment_id": s["id"],
                        "start": s["start"],
                        "end": s["end"],
                        "page": s["page"],
                        "features": extract_features(text[s["start"] : s["end"]]),
                        "sentence_lengths": [
                            {"start": t["start"], "end": t["end"], "words": len(words(text[t["start"] : t["end"]]))}
                            for t in s["sentences"]
                        ],
                        "category": "unvalidated",
                        "confidence": None,
                    }
                )
        return {
            "engine": "indicators",
            "status": status,
            "category": "Indeterminate (experimental)",
            "eligible_words": n,
            "minimum_words": 200,
            "probability": None,
            "confidence": None,
            "out_of_distribution": "unsupported_language" if unsupported else "not_validated",
            "language": language,
            "domain": domain,
            "document_type": document_type,
            "features": extract_features(prose) if status == "experimental" else {},
            "segments": measured,
            "model": MODEL_CARD,
            "limitations": [
                LIMITATION,
                "English declaration and script checks are not reliable language identification.",
                "No discipline or English-proficiency subgroup has been validated.",
            ],
            "human_review_steps": [
                "Inspect extraction and excluded text.",
                "Review drafts and source evidence.",
                "Discuss writing choices with the author; do not infer authorship from these metrics.",
            ],
        }
