"""Make sure that each runbook section fits in one chunk of the search index."""

import re
from importlib.resources import files

import pytest

RUNBOOKS = files("oncall_copilot") / "runbooks"
NAMES = ["checkout-api.md", "on-call-policy.md", "payments-worker.md", "redis-cache.md"]
MAX_CHUNK_SIZE = 800  # docs/design.md, "Ingestion"


def sections(name: str) -> list[str]:
    text = (RUNBOOKS / name).read_text(encoding="utf-8")
    return re.split(r"^(?=#{1,6} )", text, flags=re.MULTILINE)[1:]


def test_all_runbooks_are_in_the_package() -> None:
    assert sorted(f.name for f in RUNBOOKS.iterdir() if f.name.endswith(".md")) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_each_section_fits_in_one_chunk(name: str) -> None:
    too_long = {s.splitlines()[0]: len(s) for s in sections(name) if len(s.strip()) > MAX_CHUNK_SIZE}
    assert not too_long


@pytest.mark.parametrize("name", NAMES)
def test_headings_are_unique(name: str) -> None:
    headings = [s.splitlines()[0] for s in sections(name)]
    assert len(headings) == len(set(headings))
