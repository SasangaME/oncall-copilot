"""Make sure that the package and the libraries it needs can be imported."""

from importlib import import_module

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "oncall_copilot",
        "alembic",
        "bm25s",
        "chromadb",
        "fastembed",
        "langchain_anthropic",
        "langchain_chroma",
        "langchain_core",
        "langchain_text_splitters",
        "langgraph.graph",
        "psycopg",
        "pydantic",
        "pydantic_settings",
        "sqlalchemy",
    ],
)
def test_module_can_be_imported(module: str) -> None:
    import_module(module)
