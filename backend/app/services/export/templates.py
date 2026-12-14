"""Conference/journal template definitions (configurable; extend via TEMPLATES)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    citation_style: str
    latex_class: str
    latex_options: str
    columns: int
    font: str
    font_size: float
    heading_numbering: str  # roman | arabic | none
    abstract_max_words: int
    keywords_min: int
    keywords_max: int
    keywords_label: str
    required_sections: tuple[str, ...]
    ai_disclosure: str
    extra_preamble: str = ""
    notes: list[str] = field(default_factory=list)


_COMMON_REQUIRED = ("abstract", "introduction", "conclusion", "references")

TEMPLATES: dict[str, Template] = {
    "ieee": Template(
        key="ieee", name="IEEE Conference (IEEEtran)", citation_style="ieee", latex_class="IEEEtran",
        latex_options="conference", columns=2, font="Times-Roman", font_size=10, heading_numbering="roman",
        abstract_max_words=250, keywords_min=3, keywords_max=6, keywords_label="Index Terms",
        required_sections=_COMMON_REQUIRED,
        ai_disclosure="IEEE requires disclosure of AI-generated content (text, figures, code) in the "
                      "acknowledgments section, identifying the AI system and the sections it affected.",
        extra_preamble="\\usepackage{cite}\n\\usepackage{amsmath,amssymb}\n\\usepackage{graphicx}\n\\usepackage{url}",
    ),
    "acm": Template(
        key="acm", name="ACM (acmart sigconf)", citation_style="acm", latex_class="acmart",
        latex_options="sigconf", columns=2, font="Times-Roman", font_size=9, heading_numbering="arabic",
        abstract_max_words=250, keywords_min=3, keywords_max=8, keywords_label="Keywords",
        required_sections=_COMMON_REQUIRED,
        ai_disclosure="ACM policy: use of generative AI must be fully disclosed in the acknowledgments or "
                      "elsewhere in the work; AI tools cannot be listed as authors.",
    ),
    "springer": Template(
        key="springer", name="Springer LNCS (llncs)", citation_style="springer", latex_class="llncs",
        latex_options="runningheads", columns=1, font="Times-Roman", font_size=10, heading_numbering="arabic",
        abstract_max_words=250, keywords_min=3, keywords_max=6, keywords_label="Keywords",
        required_sections=_COMMON_REQUIRED,
        ai_disclosure="Springer Nature: LLMs do not satisfy authorship criteria; their use should be documented "
                      "in the Methods section (or a suitable alternative part of the manuscript).",
        extra_preamble="\\usepackage{graphicx}\n\\usepackage{amsmath}",
    ),
    "elsevier": Template(
        key="elsevier", name="Elsevier (elsarticle)", citation_style="elsevier", latex_class="elsarticle",
        latex_options="preprint,12pt", columns=1, font="Times-Roman", font_size=11, heading_numbering="arabic",
        abstract_max_words=250, keywords_min=1, keywords_max=7, keywords_label="Keywords",
        required_sections=_COMMON_REQUIRED,
        ai_disclosure="Elsevier requires a 'Declaration of generative AI and AI-assisted technologies in the "
                      "writing process' section placed before the references.",
        extra_preamble="\\usepackage{amsmath}\n\\usepackage{graphicx}",
    ),
    "apa": Template(
        key="apa", name="APA 7th (manuscript)", citation_style="apa", latex_class="article",
        latex_options="12pt", columns=1, font="Times-Roman", font_size=12, heading_numbering="none",
        abstract_max_words=250, keywords_min=3, keywords_max=5, keywords_label="Keywords",
        required_sections=_COMMON_REQUIRED,
        ai_disclosure="APA: describe how AI tools were used in the Method section (or equivalent) and cite the "
                      "tool; AI cannot be an author.",
        extra_preamble="\\usepackage[margin=1in]{geometry}\n\\usepackage{setspace}\n\\doublespacing",
    ),
}


def get_template(key: str) -> Template:
    return TEMPLATES.get(key.lower(), TEMPLATES["ieee"])


def roman(n: int) -> str:
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


def heading_label(t: Template, index: int) -> str:
    if t.heading_numbering == "roman":
        return f"{roman(index)}. "
    if t.heading_numbering == "arabic":
        return f"{index} "
    return ""
