"""Shared style targets for the writer and independent reviewer."""

from typing import Literal

WritingStyle = Literal["normal", "structured", "academic"]

STYLE_TARGETS: dict[WritingStyle, str] = {
    "normal": (
        "Normal: use the words a knowledgeable person would use explaining this to one reader. "
        "Name the actor and use concrete verbs instead of administrative labels. "
        "For example, 'We will contact you for the purpose of scheduling' becomes "
        "'We’ll get in touch to find a time that works.' Avoid forced informality and filler."
    ),
    "structured": (
        "Clear & Structured: lead with the decision or main point. Group related actions in a logical "
        "sequence; keep each condition beside its action. Prefer short, parallel statements where useful. "
        "Do not add headings, bullets or numbering to running prose."
    ),
    "academic": (
        "Academic: use precise disciplinary terminology and distinguish evidence, interpretation and "
        "limitations. Preserve hedging and the strength of each inference. Prefer direct verbs over "
        "inflated language. Do not turn a first-person response into an impersonal report."
    ),
}

STYLE_REVIEW: dict[WritingStyle, str] = {
    "normal": "Flag stilted wording, stacked promises and empty modifiers. Suggest a spoken alternative.",
    "structured": "Flag buried decisions, disordered steps and ambiguous links between conditions and actions.",
    "academic": "Flag imprecise terminology, unsupported causal wording and changes in evidential strength.",
}
