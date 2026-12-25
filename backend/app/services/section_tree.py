"""Sibling order comes from the input; persist preorder for flat manuscript readers."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.models import ResearchSection

PRELIMINARIES = ("thesis_submission", "thesis_rights", "abstract", "keywords", "thesis_acknowledgements",
                 "thesis_biography")
MANUAL_LISTS = ("thesis_figures", "thesis_tables", "thesis_supplements")
FRONT_MATTER = PRELIMINARIES + MANUAL_LISTS
BACK_MATTER = ("references", "thesis_appendices")
UNNUMBERED = set(FRONT_MATTER + BACK_MATTER)


@dataclass(frozen=True)
class OutlineEntry:
    section: ResearchSection
    number: str | None
    role: str

    @property
    def title(self) -> str:
        return f"{self.number} {self.section.title}" if self.number else self.section.title


def outline_entries(sections: Sequence[ResearchSection], thesis: bool) -> list[OutlineEntry]:
    children: dict[UUID | None, list[ResearchSection]] = defaultdict(list)
    for section in sections:
        if section.parent_id is not None and (not thesis or section.key in UNNUMBERED):
            raise ValueError("Only thesis body sections can be nested")
        children[section.parent_id].append(section)
    if not thesis:
        return [OutlineEntry(s, None, s.key) for s in sections]

    roots = children[None]
    front = sorted((s for s in roots if s.key in FRONT_MATTER), key=lambda s: FRONT_MATTER.index(s.key))
    body = [s for s in roots if s.key not in UNNUMBERED]
    back = sorted((s for s in roots if s.key in BACK_MATTER), key=lambda s: BACK_MATTER.index(s.key))
    result = [OutlineEntry(s, None, s.key) for s in front]
    stack = [OutlineEntry(s, str(i), s.key) for i, s in enumerate(body, 1)][::-1]
    while stack:
        entry = stack.pop()
        if entry.number and entry.number.count(".") >= 9:
            raise ValueError("Thesis outlines support up to nine heading levels for Word export")
        result.append(entry)
        for i, child in reversed(list(enumerate(children[entry.section.id], 1))):
            stack.append(OutlineEntry(child, f"{entry.number}.{i}", entry.role))
    result.extend(OutlineEntry(s, None, s.key) for s in back)
    if len(result) != len(sections):
        raise ValueError("Choose a body section in this thesis, outside the section's own subtree")
    return result
