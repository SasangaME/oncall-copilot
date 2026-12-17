"""Search the runbooks with vectors and with BM25, and merge the results.

The vectors find text with a similar meaning. BM25 finds exact words, such as an error code or a service name.
"""

import re

import bm25s
import numpy as np
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.runnables import Runnable, RunnableLambda

from oncall_copilot.config import get_settings
from oncall_copilot.rag.index import LocalEmbeddings, open_index

CHUNKS_PER_SEARCH = 5
CANDIDATES = 10
"""The number of chunks that each of the two searches gives to the fusion."""
RANK_CONSTANT = 60

_WORD = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
# Common words agree with many chunks and move the good vector results down. This list does not contain words that
# describe a fault, such as "down", "up", "out" and "off". Many standard lists remove them.
_STOP_WORDS = frozenset(
    """a an and are as at be but by can cannot did do does for from had has have how i if in into is it its me my no
    not of on or our s should t that the their them then there these they this to us was we were what when where which
    who why will with would you your""".split()
)


class RunbookSearch:
    """The three search methods. The app uses `hybrid`. The other methods are its parts."""

    def __init__(self, index: Chroma) -> None:
        self._index = index
        # Read the chunks from Chroma, so that the two indexes always contain the same chunks.
        saved = index.get(include=["documents", "metadatas"])
        self._chunks = [
            Document(id=id_, page_content=text, metadata=metadata)
            for id_, text, metadata in zip(saved["ids"], saved["documents"], saved["metadatas"], strict=True)
        ]
        self._bm25 = bm25s.BM25()
        self._bm25.index([split_words(chunk.page_content) for chunk in self._chunks], show_progress=False)

    def vector(self, query: str, k: int = CHUNKS_PER_SEARCH) -> list[Document]:
        return self._index.similarity_search(query, k=k)

    def keyword(self, query: str, k: int = CHUNKS_PER_SEARCH) -> list[Document]:
        """Return the chunks with the highest BM25 scores. A chunk without a word of the query is not a result."""
        words = split_words(query)
        if not words:  # bm25s raises an error for an empty query
            return []
        scores = self._bm25.get_scores(words)
        best = np.argsort(-scores, kind="stable")[:k]
        return [self._chunks[i] for i in best if scores[i] > 0]

    def hybrid(self, query: str, k: int = CHUNKS_PER_SEARCH) -> list[Document]:
        # The vector results are first, so they also have priority if two scores are equal.
        return merge_ranks([self.vector(query, CANDIDATES), self.keyword(query, CANDIDATES)])[:k]


def merge_ranks(results: list[list[Document]]) -> list[Document]:
    """Merge the lists with reciprocal rank fusion. If two scores are equal, the order of the lists decides."""
    chunks: dict[str, Document] = {}
    scores: dict[str, float] = {}
    for result in results:
        for rank, chunk in enumerate(result, 1):
            chunks.setdefault(chunk.id, chunk)
            scores[chunk.id] = scores.get(chunk.id, 0) + 1 / (RANK_CONSTANT + rank)
    return [chunks[id_] for id_ in sorted(scores, key=scores.__getitem__, reverse=True)]


def split_words(text: str) -> list[str]:
    """Return the words for BM25. A name such as `checkout-api` gives the full name and also its parts."""
    words = []
    for word in _WORD.findall(text.lower()):
        parts = re.split("[-_]", word)
        words += [word, *parts] if len(parts) > 1 else parts
    return [word for word in words if word not in _STOP_WORDS]


def open_retriever() -> Runnable[str, list[Document]]:
    """Return the hybrid search of the runbook index that the settings select."""
    search = RunbookSearch(open_index(get_settings().runbook_index_dir, LocalEmbeddings()))
    return RunnableLambda(search.hybrid)
