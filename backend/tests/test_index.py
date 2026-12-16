from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings

from oncall_copilot.rag.index import build_index, open_index


class WordEmbeddings(Embeddings):
    """Count some words, so that the tests do not download a model."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0 * text.lower().count(word) for word in ("memory", "key", "deploy")] + [0.1]


class BrokenEmbeddings(WordEmbeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("no model")


@pytest.fixture
def runbooks(tmp_path: Path) -> Path:
    folder = tmp_path / "runbooks"
    folder.mkdir()
    (folder / "redis.md").write_text("# redis\n\n## Full\n\nmemory memory")
    (folder / "worker.md").write_text("# worker\n\n## Expired\n\nkey")
    return folder


def test_search_returns_the_source_and_a_cosine_distance(runbooks: Path, tmp_path: Path) -> None:
    assert build_index(runbooks, tmp_path / "index", WordEmbeddings()) == 2

    index = open_index(tmp_path / "index", WordEmbeddings())
    [(chunk, distance), _] = index.similarity_search_with_score("memory memory", k=2)

    assert chunk.metadata == {"file": "redis.md", "heading": "Full"}
    assert distance == pytest.approx(0, abs=1e-6)
    assert index.similarity_search_with_score("memory" * 50, k=1)[0][1] < 0.01  # the length has no effect


def test_second_build_removes_old_chunks(runbooks: Path, tmp_path: Path) -> None:
    build_index(runbooks, tmp_path / "index", WordEmbeddings())
    (runbooks / "redis.md").unlink()
    build_index(runbooks, tmp_path / "index", WordEmbeddings())

    found = open_index(tmp_path / "index", WordEmbeddings()).similarity_search("memory", k=5)
    assert [chunk.metadata["file"] for chunk in found] == ["worker.md"]


def test_failed_build_keeps_the_old_index(runbooks: Path, tmp_path: Path) -> None:
    build_index(runbooks, tmp_path / "index", WordEmbeddings())
    with pytest.raises(RuntimeError):
        build_index(runbooks, tmp_path / "index", BrokenEmbeddings())
    assert len(open_index(tmp_path / "index", WordEmbeddings()).similarity_search("key", k=5)) == 2


def test_missing_index_or_runbooks_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="rag.index"):
        open_index(tmp_path / "index", WordEmbeddings())
    assert not (tmp_path / "index").exists()
    (tmp_path / "index").mkdir()
    with pytest.raises(FileNotFoundError, match="rag.index"):
        open_index(tmp_path / "index", WordEmbeddings())
    with pytest.raises(ValueError):
        build_index(tmp_path / "index", tmp_path / "index", WordEmbeddings())
