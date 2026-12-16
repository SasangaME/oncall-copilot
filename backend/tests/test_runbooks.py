"""Make sure that each section of the payments runbooks is one chunk of the search index."""

import pytest

from oncall_copilot.rag.chunks import split_runbook
from oncall_copilot.rag.index import PAYMENTS_RUNBOOKS

NAMES = ["checkout-api.md", "on-call-policy.md", "payments-worker.md", "redis-cache.md"]


def test_all_runbooks_are_in_the_package() -> None:
    assert sorted(f.name for f in PAYMENTS_RUNBOOKS.iterdir() if f.name.endswith(".md")) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_each_section_is_one_chunk(name: str) -> None:
    """A heading that occurs two times is a section that is too long, or a duplicate heading."""
    text = (PAYMENTS_RUNBOOKS / name).read_text(encoding="utf-8")
    headings = [chunk.metadata["heading"] for chunk in split_runbook(text, name)]
    assert len(headings) > 1
    assert len(headings) == len(set(headings))
