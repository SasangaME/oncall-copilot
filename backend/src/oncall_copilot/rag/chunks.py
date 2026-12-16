"""Divide Markdown runbooks into chunks, one for each section."""

import re
from importlib.resources.abc import Traversable
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

MAX_CHUNK_SIZE = 800
CHUNK_OVERLAP = 100

_HEADING = re.compile(r"(#{1,6})\s+(.+?)(?:\s+#+)?\s*")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_splitter = RecursiveCharacterTextSplitter(chunk_size=MAX_CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)


def split_runbook(text: str, file: str) -> list[Document]:
    """Return the chunks of one runbook.

    Each chunk starts with the path of its headings, so that the search can match the service name in the title.
    This line does not count towards the maximum size. The metadata gives the file and the heading for citations.
    """
    chunks = []
    for path, body in _sections(text, file):
        for part in _splitter.split_text(body):
            chunks.append(
                Document(
                    id=f"{file}#{len(chunks)}",
                    page_content=f"{' > '.join(path)}\n\n{part}",
                    metadata={"file": file, "heading": path[-1]},
                )
            )
    return chunks


def load_chunks(runbooks: Path | Traversable) -> list[Document]:
    """Return the chunks of all the Markdown files in a folder and its subfolders."""
    chunks = []
    for name, file in sorted(_markdown_files(runbooks)):
        chunks += split_runbook(file.read_text(encoding="utf-8"), name)
    return chunks


def _markdown_files(folder: Path | Traversable, prefix: str = "") -> list[tuple[str, Path | Traversable]]:
    found = []
    for item in folder.iterdir():
        if item.is_dir():
            found += _markdown_files(item, f"{prefix}{item.name}/")
        elif item.name.endswith(".md"):
            found.append((f"{prefix}{item.name}", item))
    return found


def _sections(text: str, file: str) -> list[tuple[list[str], str]]:
    """Return the heading path and the text of each section that is not empty.

    MarkdownHeaderTextSplitter from LangChain is not suitable, because it removes the indentation of nested lists
    and code.
    """
    sections: list[tuple[list[str], list[str]]] = [([file], [])]
    parents: list[tuple[int, str]] = []
    fence = ""
    for line in text.splitlines():
        if marker := _FENCE.fullmatch(line):
            ticks, info = marker.groups()
            if not fence:
                fence = ticks
            elif ticks.startswith(fence) and not info.strip():
                fence = ""
        elif not fence and (heading := _HEADING.fullmatch(line)):
            level = len(heading[1])
            parents = [p for p in parents if p[0] < level] + [(level, heading[2])]
            sections.append(([title for _, title in parents], []))
            continue
        sections[-1][1].append(line)
    joined = [(path, "\n".join(lines).strip("\n")) for path, lines in sections]
    return [(path, body) for path, body in joined if body.strip()]
