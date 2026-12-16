"""Build and open the Chroma index of the runbooks.

Build the index with `python -m oncall_copilot.rag.index`.
"""

import argparse
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

import chromadb
from chromadb.errors import NotFoundError
from fastembed import TextEmbedding
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

from oncall_copilot.config import get_settings
from oncall_copilot.rag.chunks import load_chunks

COLLECTION = "runbooks"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
PAYMENTS_RUNBOOKS = files("oncall_copilot") / "runbooks"


class LocalEmbeddings(Embeddings):
    """Calculate the embeddings on this computer. The first use downloads the model."""

    def __init__(self) -> None:
        self._model = TextEmbedding(EMBEDDING_MODEL)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


def build_index(runbooks: Path | Traversable, index_dir: Path, embeddings: Embeddings) -> int:
    """Replace the index with the chunks of these runbooks, and return the number of chunks."""
    chunks = load_chunks(runbooks)
    if not chunks:
        raise ValueError(f"There are no runbooks in {runbooks}")
    # Calculate the vectors first. If this fails, the old index stays.
    vectors = embeddings.embed_documents([chunk.page_content for chunk in chunks])

    client = _client(index_dir)
    try:
        client.delete_collection(COLLECTION)
    except NotFoundError:
        pass
    collection = client.create_collection(
        COLLECTION, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
    )
    collection.add(
        ids=[chunk.id for chunk in chunks],
        documents=[chunk.page_content for chunk in chunks],
        metadatas=[chunk.metadata for chunk in chunks],
        embeddings=vectors,
    )
    return len(chunks)


def open_index(index_dir: Path, embeddings: Embeddings) -> Chroma:
    """Open an index that build_index() made."""
    message = f"There is no runbook index in {index_dir}. Run: python -m oncall_copilot.rag.index"
    if not index_dir.is_dir():  # Chroma would make an empty index here
        raise FileNotFoundError(message)
    try:
        return Chroma(
            COLLECTION,
            embedding_function=embeddings,
            client=_client(index_dir),
            create_collection_if_not_exists=False,
        )
    except NotFoundError as error:
        raise FileNotFoundError(message) from error


def _client(index_dir: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(index_dir, chromadb.Settings(anonymized_telemetry=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the search index of the runbooks.")
    parser.add_argument("--runbooks", type=Path, default=PAYMENTS_RUNBOOKS, help="folder of Markdown files")
    parser.add_argument("--index", type=Path, default=get_settings().runbook_index_dir, help="output folder")
    args = parser.parse_args()
    count = build_index(args.runbooks, args.index, LocalEmbeddings())
    print(f"Saved {count} chunks in {args.index}")


if __name__ == "__main__":
    main()
