"""Deterministic academic writing-quality metrics.

Every score is computed from explicit, documented criteria so that authors can see *why* a score
was assigned. LLM reviewers add qualitative issues on top, but never set these numbers.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[(\"'])")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
CITATION_MARK = re.compile(
    r"\[@[\w:\-.,@ ]+\]|\[\d+(?:[,\u2013\-]\s*\d+)*\]|"
    r"\([A-Z][A-Za-z\-]+(?: et al\.)?(?:,| and [A-Z][a-z]+,)? \d{4}[a-z]?\)|\\cite\{"
)

REDUNDANT_PHRASES = {
    "in order to": "to",
    "due to the fact that": "because",
    "it is important to note that": "(state the point directly)",
    "it should be noted that": "(state the point directly)",
    "a total of": "(omit)",
    "each and every": "each",
    "first and foremost": "first",
    "the reason why is that": "because",
    "in the event that": "if",
    "at this point in time": "now",
    "has the ability to": "can",
    "is able to": "can",
    "a large number of": "many",
    "in spite of the fact that": "although",
    "for the purpose of": "to / for",
    "with regard to": "regarding",
    "plays a crucial role in": "(name the specific effect)",
    "in today's world": "(omit or specify the context)",
    "in today's rapidly evolving": "(omit or specify the context)",
    "delve into": "examine",
    "a myriad of": "many",
    "it is worth mentioning that": "(state the point directly)",
    "needless to say": "(omit)",
    "as a matter of fact": "(omit)",
    "past history": "history",
    "future plans": "plans",
    "end result": "result",
    "completely eliminate": "eliminate",
}

STRONG_CLAIMS = re.compile(
    r"\b(prove[sd]?|always|never|undoubtedly|clearly demonstrates?|significantly (?:outperform|improve)s?|"
    r"state[- ]of[- ]the[- ]art|best|first(?: to)?|guarantee[sd]?|revolutioni[sz]e[sd]?|"
    r"outperform(?:s|ed)?|superior|novel|unprecedented|widely (?:used|adopted|accepted)|"
    r"(?:most|many) (?:researchers|studies)|it is (?:well[- ])?known)\b",
    re.I,
)
NUMERIC_CLAIM = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent|x|times|fold)\b", re.I)
TRANSITIONS = {
    "however", "therefore", "moreover", "furthermore", "consequently", "in contrast", "similarly",
    "nevertheless", "thus", "hence", "additionally", "specifically", "for example", "for instance",
    "in particular", "as a result", "on the other hand", "accordingly", "notably", "meanwhile",
    "subsequently", "conversely", "likewise", "in addition", "finally", "first", "second", "third",
}
PASSIVE = re.compile(r"\b(?:is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?\w+(?:ed|en)\b", re.I)
CONTRACTION = re.compile(r"\b\w+'(?:t|re|ve|ll|d|s|m)\b", re.I)
FIRST_PERSON = re.compile(r"\b(?:I|we|our|us|my)\b")
ACRONYM_DEF = re.compile(r"\(([A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*s?)\)")
ACRONYM_USE = re.compile(r"\b([A-Z]{2,}[A-Za-z0-9]*s?)\b")
VARIANT_PAIRS = [
    ("data set", "dataset"), ("e-mail", "email"), ("on-line", "online"), ("real time", "real-time"),
    ("machine-learning", "machine learning"), ("deep-learning", "deep learning"), ("fine-tuning", "finetuning"),
    ("pre-trained", "pretrained"), ("multi-agent", "multiagent"), ("large-language model", "large language model"),
]


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    return [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) > 2]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n|\n", text) if len(p.split()) >= 5]


def words(text: str) -> list[str]:
    return WORD.findall(text)


def _syllables(word: str) -> int:
    w = word.lower()
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups) - (1 if w.endswith("e") and len(groups) > 1 else 0)
    return max(1, n)


def _clamp(x: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, x))


def mattr(tokens: list[str], window: int = 50) -> float:
    """Moving-average type-token ratio (length-robust lexical diversity)."""
    t = [w.lower() for w in tokens]
    if len(t) < window:
        return len(set(t)) / len(t) if t else 0.0
    ratios = [len(set(t[i : i + window])) / window for i in range(0, len(t) - window + 1, 5)]
    return sum(ratios) / len(ratios)


@dataclass
class Issue:
    category: str
    severity: str  # info | minor | major
    message: str
    excerpt: str | None = None
    suggestion: str | None = None

    def dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class WritingReport:
    metrics: dict = field(default_factory=dict)
    scores: dict = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    criteria: dict = field(default_factory=dict)

    def dict(self) -> dict:
        return {"metrics": self.metrics, "scores": self.scores, "criteria": self.criteria,
                "issues": [i.dict() for i in self.issues]}


CRITERIA = {
    "sentence_variation": "Coefficient of variation of sentence length; 0.35-0.65 is ideal (100). "
                          "Penalised linearly outside that band.",
    "sentence_openings": "Share of sentences whose first two words repeat an earlier opening; "
                         "score = 100 - 250 x repeat_ratio.",
    "conciseness": "Redundant/filler phrases per 1000 words; score = 100 - 12 x rate.",
    "lexical_diversity": "MATTR(50); 0.72+ = 100, scaled down linearly to 0.50 = 0.",
    "readability": "Flesch reading ease; academic target 15-50 (100). Penalised outside the band.",
    "complexity": "Share of sentences > 40 words; score = 100 - 300 x share.",
    "transitions": "Share of paragraphs (after the first) opening with or containing a logical transition; "
                   "target >= 40%.",
    "evidence_support": "Share of strong or numeric claims carrying a citation marker.",
    "terminology_consistency": "Mixed spelling variants and acronyms used before definition; -15 per issue.",
    "repetition": "Repeated content 4-grams per 1000 words; score = 100 - 8 x rate.",
}


def analyze_text(text: str, voice: dict | None = None) -> WritingReport:
    rep = WritingReport(criteria=CRITERIA)
    sents = sentences(text)
    toks = words(CITATION_MARK.sub(" ", text))
    paras = paragraphs(text)
    n_words = len(toks)
    if n_words < 30 or not sents:
        rep.metrics = {"word_count": n_words, "sentence_count": len(sents)}
        rep.scores = {"overall": None}
        rep.issues.append(Issue("completeness", "info", "Too little text to evaluate writing quality."))
        return rep

    lens = [len(words(s)) for s in sents]
    mean_len = statistics.mean(lens)
    cv = statistics.pstdev(lens) / mean_len if mean_len else 0
    rep.metrics.update(word_count=n_words, sentence_count=len(sents), paragraph_count=len(paras),
                       mean_sentence_length=round(mean_len, 1), sentence_length_cv=round(cv, 3))
    sv = 100 if 0.35 <= cv <= 0.65 else _clamp(100 - abs(cv - (0.35 if cv < 0.35 else 0.65)) * 250)
    if cv < 0.3:
        rep.issues.append(Issue("sentence_variation", "minor",
                                f"Sentence lengths are uniform (CV={cv:.2f}). Mix short emphatic sentences "
                                "with longer explanatory ones where the argument calls for it."))

    # Repeated openings
    openings = [" ".join(words(s)[:2]).lower() for s in sents if len(words(s)) >= 2]
    counts = Counter(openings)
    repeats = sum(c - 1 for c in counts.values() if c > 1)
    rep_ratio = repeats / len(openings) if openings else 0
    so = _clamp(100 - 250 * rep_ratio)
    for op, c in counts.most_common(3):
        if c >= 3:
            rep.issues.append(Issue("sentence_openings", "minor", f'{c} sentences begin with "{op}".',
                                    suggestion="Vary sentence openings by leading with the subject, a "
                                               "transition, or a subordinate clause as the logic requires."))

    # Redundancy
    low = text.lower()
    red_hits = []
    for phrase, alt in REDUNDANT_PHRASES.items():
        k = low.count(phrase)
        if k:
            red_hits.append((phrase, k))
            rep.issues.append(Issue("conciseness", "minor", f'"{phrase}" used {k}x.', excerpt=phrase,
                                    suggestion=f"Consider: {alt}"))
    red_rate = sum(k for _, k in red_hits) * 1000 / n_words
    cc = _clamp(100 - 12 * red_rate)

    md = mattr(toks)
    ld = _clamp((md - 0.50) / 0.22 * 100)

    syl = sum(_syllables(w) for w in toks)
    flesch = 206.835 - 1.015 * (n_words / len(sents)) - 84.6 * (syl / n_words)
    rd = 100 if 15 <= flesch <= 50 else _clamp(100 - (15 - flesch if flesch < 15 else flesch - 50) * 3)

    long_share = sum(1 for x in lens if x > 40) / len(lens)
    cx = _clamp(100 - 300 * long_share)
    for s in sents:
        if len(words(s)) > 50:
            rep.issues.append(Issue("complexity", "minor", f"Very long sentence ({len(words(s))} words).",
                                    excerpt=s[:200], suggestion="Split into two sentences at the main clause."))

    # Transitions between paragraphs
    if len(paras) > 1:
        with_t = sum(1 for p in paras[1:] if any(re.search(rf"\b{re.escape(t)}\b", p[:160].lower())
                                                 for t in TRANSITIONS))
        t_share = with_t / (len(paras) - 1)
        tr = _clamp(t_share / 0.4 * 100)
    else:
        t_share, tr = None, 100.0

    # Evidence support: strong/numeric claims without citations
    claim_sents = [s for s in sents if STRONG_CLAIMS.search(s) or NUMERIC_CLAIM.search(s)]
    unsupported = [s for s in claim_sents if not CITATION_MARK.search(s)]
    ev = 100.0 if not claim_sents else _clamp(100 * (1 - len(unsupported) / len(claim_sents)))
    for s in unsupported[:10]:
        rep.issues.append(Issue("unsupported_claim", "major",
                                "Strong or quantitative claim without a citation or author-supplied evidence.",
                                excerpt=s[:240],
                                suggestion="Add a verified citation, cite your own results, or soften the claim."))

    # Terminology consistency
    term_issues = 0
    for a, b in VARIANT_PAIRS:
        if re.search(rf"\b{re.escape(a)}\b", low) and re.search(rf"\b{re.escape(b)}\b", low):
            term_issues += 1
            rep.issues.append(Issue("terminology", "minor", f'Both "{a}" and "{b}" are used.',
                                    suggestion="Choose one form and use it consistently."))
    defined = {m.group(1).rstrip("s") for m in ACRONYM_DEF.finditer(text)}
    seen: set[str] = set()
    for m in ACRONYM_USE.finditer(text):
        ac = m.group(1).rstrip("s")
        if ac in seen or len(ac) < 2 or ac in {"AI", "IEEE", "ACM", "APA", "DOI", "URL", "PDF", "USA", "UK"}:
            continue
        seen.add(ac)
        if ac not in defined:
            term_issues += 1
            rep.issues.append(Issue("terminology", "info", f'Acronym "{ac}" is never defined.',
                                    suggestion="Define it at first use, e.g. 'Full Name (ACR)'."))
    tc = _clamp(100 - 15 * term_issues)

    # Repetition of content 4-grams
    lw = [w.lower() for w in toks]
    grams = Counter(tuple(lw[i : i + 4]) for i in range(len(lw) - 3))
    stop = {"the", "of", "and", "a", "to", "in", "is", "for", "on", "that", "with", "as", "by", "this", "be"}
    rep_grams = {g: c for g, c in grams.items() if c >= 3 and sum(1 for w in g if w not in stop) >= 2}
    rp = _clamp(100 - 8 * (sum(rep_grams.values()) * 1000 / n_words))
    for g, c in sorted(rep_grams.items(), key=lambda x: -x[1])[:3]:
        rep.issues.append(Issue("repetition", "minor", f'Phrase "{" ".join(g)}" repeated {c}x.'))

    passive_ratio = len(PASSIVE.findall(text)) / len(sents)
    rep.metrics.update(
        repeated_opening_ratio=round(rep_ratio, 3), redundant_phrase_rate_per_1k=round(red_rate, 2),
        mattr=round(md, 3), flesch_reading_ease=round(flesch, 1), long_sentence_share=round(long_share, 3),
        transition_paragraph_share=None if t_share is None else round(t_share, 3),
        claim_sentences=len(claim_sents), unsupported_claims=len(unsupported),
        passive_per_sentence=round(passive_ratio, 2),
        mean_paragraph_words=round(n_words / max(1, len(paras)), 1),
        contractions=len(CONTRACTION.findall(text)), first_person=len(FIRST_PERSON.findall(text)),
    )
    rep.scores = {
        "sentence_variation": round(sv), "sentence_openings": round(so), "conciseness": round(cc),
        "lexical_diversity": round(ld), "readability": round(rd), "complexity": round(cx),
        "transitions": round(tr), "evidence_support": round(ev), "terminology_consistency": round(tc),
        "repetition": round(rp),
    }
    if voice:
        rep.scores["voice_consistency"] = round(_voice_score(rep, voice, low))
    weights = {"evidence_support": 2.0, "terminology_consistency": 1.2, "conciseness": 1.2, "repetition": 1.0}
    total = sum(v * weights.get(k, 1.0) for k, v in rep.scores.items())
    wsum = sum(weights.get(k, 1.0) for k in rep.scores)
    rep.scores["overall"] = round(total / wsum)
    return rep


def _voice_score(rep: WritingReport, voice: dict, low_text: str) -> float:
    """Distance between measured style and the author's voice profile targets."""
    score = 100.0
    target_len = {"simple": 16, "moderate": 22, "complex": 28}.get(voice.get("sentence_complexity", ""), None)
    if target_len:
        score -= min(40, abs(rep.metrics["mean_sentence_length"] - target_len) * 3)
    target_para = {"short": 90, "medium": 150, "long": 220}.get(voice.get("paragraph_length", ""), None)
    if target_para:
        score -= min(30, abs(rep.metrics["mean_paragraph_words"] - target_para) / 5)
    if voice.get("formality") == "formal" and rep.metrics["contractions"]:
        score -= min(20, rep.metrics["contractions"] * 4)
        rep.issues.append(Issue("voice", "minor", "Contractions found in formal academic text."))
    for term in voice.get("avoid_terms", []) or []:
        if term and re.search(rf"\b{re.escape(term.lower())}\b", low_text):
            score -= 5
            rep.issues.append(Issue("voice", "minor", f'Avoided term "{term}" is used.'))
    return _clamp(score)


def learn_voice(samples: list[str]) -> dict:
    """Derive measurable style features from the author's own consented writing samples."""
    text = "\n\n".join(samples)
    rep = analyze_text(text)
    m = rep.metrics
    if not m.get("mean_sentence_length"):
        return {}
    msl = m["mean_sentence_length"]
    mpw = m["mean_paragraph_words"]
    return {
        "mean_sentence_length": msl,
        "sentence_length_cv": m["sentence_length_cv"],
        "mean_paragraph_words": mpw,
        "passive_per_sentence": m["passive_per_sentence"],
        "uses_first_person": m["first_person"] / max(1, m["sentence_count"]) > 0.05,
        "sentence_complexity": "simple" if msl < 18 else ("complex" if msl > 26 else "moderate"),
        "paragraph_length": "short" if mpw < 110 else ("long" if mpw > 190 else "medium"),
        "readability": m["flesch_reading_ease"],
    }


def word_count(text: str) -> int:
    return len(words(text))


def section_coverage(sections: list[dict], target_words: int) -> dict:
    total = sum(word_count(s.get("content_text") or "") for s in sections)
    empty = [s["title"] for s in sections if word_count(s.get("content_text") or "") < 30]
    return {"total_words": total, "target_words": target_words,
            "ratio": round(total / target_words, 3) if target_words else None, "empty_sections": empty,
            "length_score": round(_clamp(100 - abs(1 - total / target_words) * 100)) if target_words else None}


def safe_mean(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None and not math.isnan(v)]
    return round(sum(vals) / len(vals)) if vals else None
