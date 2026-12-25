from uuid import uuid4

import pytest

from app.models import ResearchSection
from app.services.section_tree import outline_entries


def section(key, parent=None):
    return ResearchSection(id=uuid4(), key=key, title=key, parent_id=parent.id if parent else None)


def test_preorder_respects_sibling_order_and_keeps_papers_flat():
    chapter, other, abstract, refs = map(section, ("methods", "results", "abstract", "references"))
    first, second = section("first", chapter), section("second", chapter)
    leaf = section("leaf", first)
    roots = [refs, chapter, other, abstract]
    assert [e.title for e in outline_entries(roots, False)] == ["references", "methods", "results", "abstract"]
    entries = outline_entries([leaf, first, *roots, second], True)
    assert [e.title for e in entries] == [
        "abstract", "1 methods", "1.1 first", "1.1.1 leaf", "1.2 second", "2 results", "references",
    ]


def test_rejects_unreachable_branches_and_excess_word_heading_depth():
    root = section("methods")
    child = section("data", root)
    with pytest.raises(ValueError):
        outline_entries([child], True)
    chain = [root, child]
    for i in range(7):
        chain.append(section(str(i), chain[-1]))
    assert len(outline_entries(chain, True)) == 9
    with pytest.raises(ValueError, match="nine"):
        outline_entries([*chain, section("extra", chain[-1])], True)
