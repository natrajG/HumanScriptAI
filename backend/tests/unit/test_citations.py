from dataclasses import dataclass, field

import pytest

from app.services.citations.formatting import (
    dedupe_key,
    format_reference,
    make_cite_key,
    to_bibtex,
    verify_reference,
)
from tests.conftest import DOI_A


@dataclass
class Ref:
    cite_key: str = "lovelace2023retrieval"
    entry_type: str = "inproceedings"
    title: str = "Retrieval-Augmented Generation for Knowledge-Intensive NLP"
    authors: list[str] = field(default_factory=lambda: ["Ada Lovelace", "Alan Turing"])
    year: int | None = 2023
    venue: str | None = "Proc. Test Conf."
    volume: str | None = None
    issue: str | None = None
    pages: str | None = "1-10"
    publisher: str | None = None
    doi: str | None = DOI_A
    url: str | None = None


def test_ieee_format():
    s = format_reference(Ref(), "ieee", 1)
    assert s.startswith("[1]") and "A. Lovelace" in s and "2023" in s and DOI_A in s


def test_apa_format():
    s = format_reference(Ref(), "apa")
    assert "Lovelace, A." in s and "(2023)" in s


def test_bibtex():
    b = to_bibtex(Ref())
    assert b.startswith("@inproceedings{lovelace2023retrieval,")
    assert "Ada Lovelace and Alan Turing" in b and f"doi = {{{DOI_A}}}" in b


def test_cite_key_unique_and_dedupe_key():
    k1 = make_cite_key(["Ada Lovelace"], 2023, "Retrieval Methods", set())
    k2 = make_cite_key(["Ada Lovelace"], 2023, "Retrieval Methods", {k1})
    assert k1 != k2
    assert dedupe_key("A Title", "10.1/X") == dedupe_key("a  title!", "https://doi.org/10.1/x")


@pytest.mark.usefixtures("http_mock")
async def test_verify_reference_statuses():
    ok = await verify_reference("Retrieval-Augmented Generation for Knowledge-Intensive NLP",
                                ["Ada Lovelace"], 2023, DOI_A)
    assert ok.status == "verified"
    wrong = await verify_reference("Quantum Gardening Techniques", ["Bob Nobody"], 2023, DOI_A)
    assert wrong.status in ("suspicious", "mismatch")
    missing = await verify_reference("Anything", [], 2020, "10.9999/does-not-exist")
    assert missing.status == "not_found"
    future = await verify_reference("Unknown future paper", [], 2999, None)
    assert future.status == "suspicious"
