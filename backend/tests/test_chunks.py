from pathlib import Path

from oncall_copilot.rag.chunks import CHUNK_OVERLAP, MAX_CHUNK_SIZE, load_chunks, split_runbook


def test_chunk_has_the_heading_path_and_the_source() -> None:
    chunks = split_runbook("# redis\n\nIntro\n\n## Faults\n\n### Full\n\nRestart it\n\n## Down ##\n\nWait", "redis.md")

    assert [(c.page_content, c.metadata["heading"]) for c in chunks] == [
        ("redis\n\nIntro", "redis"),
        ("redis > Faults > Full\n\nRestart it", "Full"),
        ("redis > Down\n\nWait", "Down"),
    ]
    assert {c.metadata["file"] for c in chunks} == {"redis.md"}


def test_text_without_a_heading_uses_the_file_name() -> None:
    [chunk] = split_runbook("Only text", "notes.md")
    assert chunk.metadata == {"file": "notes.md", "heading": "notes.md"}


def test_code_keeps_its_comments_and_indentation() -> None:
    body = "1. Step\n   - Nested\n\n````yaml\n# not a heading\na:\n  b: 1\n```\n# also not a heading\n````"
    [chunk] = split_runbook(f"# Title\n\n{body}", "a.md")
    assert chunk.page_content == f"Title\n\n{body}"


def test_long_section_becomes_overlapping_chunks() -> None:
    words = [f"word{i:04}" for i in range(200)]
    chunks = split_runbook("# Title\n\n" + " ".join(words), "a.md")
    parts = [c.page_content.removeprefix("Title\n\n") for c in chunks]

    assert len(parts) > 1
    assert all(len(part) <= MAX_CHUNK_SIZE for part in parts)
    assert {word for part in parts for word in part.split()} == set(words)
    for before, after in zip(parts, parts[1:]):
        shared = before[before.index(after.split()[0]) :]
        assert after.startswith(shared) and 0 < len(shared) <= CHUNK_OVERLAP
    assert len({c.id for c in chunks}) == len(chunks)


def test_load_chunks_reads_subfolders_and_only_markdown(tmp_path: Path) -> None:
    (tmp_path / "db").mkdir()
    (tmp_path / "db" / "a.md").write_text("# A\n\ntext")
    (tmp_path / "a.md").write_text("# A\n\ntext")
    (tmp_path / "a.txt").write_text("text")
    assert [c.id for c in load_chunks(tmp_path)] == ["a.md#0", "db/a.md#0"]
