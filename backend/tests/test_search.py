from pathlib import Path

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from oncall_copilot.rag.index import build_index, open_index
from oncall_copilot.rag.search import RunbookSearch, merge_ranks, split_words


class MeaningEmbeddings(Embeddings):
    """Give "memory" and "space" the same meaning, so that the tests do not download a model."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        text = text.lower()
        return [float("memory" in text or "space" in text), float("key" in text), 0.1]


@pytest.fixture
def search(tmp_path: Path) -> RunbookSearch:
    folder = tmp_path / "runbooks"
    folder.mkdir()
    (folder / "redis.md").write_text("# redis-cache\n\n## Full\n\nThe memory is full")
    (folder / "worker.md").write_text("# payments-worker\n\n## Expired\n\nThe key expired")
    (folder / "api.md").write_text("# checkout-api\n\n## Errors\n\nThe provider returns 429")
    build_index(folder, tmp_path / "index", MeaningEmbeddings())
    return RunbookSearch(open_index(tmp_path / "index", MeaningEmbeddings()))


def files(chunks: list[Document]) -> list[str]:
    return [chunk.metadata["file"] for chunk in chunks]


@pytest.mark.parametrize(
    ("query", "file"),
    [("429", "api.md"), ("Is CHECKOUT-API ok?", "api.md"), ("checkout", "api.md"), ("expired", "worker.md")],
)
def test_keyword_search_finds_only_chunks_with_the_words(search: RunbookSearch, query: str, file: str) -> None:
    assert files(search.keyword(query)) == [file]


@pytest.mark.parametrize("query", ["", "?!", "what should I do", "we cannot do this", "kafka"])
def test_hybrid_search_uses_only_vectors_when_no_word_agrees(search: RunbookSearch, query: str) -> None:
    assert search.keyword(query) == []
    assert files(search.hybrid(query)) == files(search.vector(query))


def test_hybrid_search_finds_a_synonym_and_an_exact_code(search: RunbookSearch) -> None:
    assert search.keyword("no space") == []
    assert files(search.hybrid("no space"))[0] == "redis.md"
    assert files(search.hybrid("429"))[0] == "api.md"


def test_hybrid_search_returns_each_chunk_one_time_with_its_source(search: RunbookSearch) -> None:
    found = search.hybrid("memory full")
    assert sorted(files(found)) == ["api.md", "redis.md", "worker.md"]
    assert found[0].metadata == {"file": "redis.md", "heading": "Full"}
    assert len(search.hybrid("memory full", k=1)) == 1


def test_merge_prefers_chunks_in_both_lists_and_then_the_first_list() -> None:
    a, b, c = (Document(name, id=name) for name in "abc")
    assert merge_ranks([[a, b], [c, b]]) == [b, a, c]
    assert merge_ranks([[], []]) == []


def test_words_keep_names_codes_and_fault_words() -> None:
    assert split_words("Why is `redis-cache` DOWN? used_memory, OOMKilled (p99)") == [
        "redis-cache", "redis", "cache", "down", "used_memory", "used", "memory", "oomkilled", "p99",
    ]  # fmt: skip
