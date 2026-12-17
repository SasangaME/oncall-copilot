from typing import Any

import pytest
from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda

from oncall_copilot.rag.chain import CitedAnswer, RagAnswer, Source, build_rag_chain

CHUNKS = [
    Document("redis > Full\n\nRestart {it}", metadata={"file": "redis.md", "heading": "Full"}),
    Document("api > Slow\n\nCheck redis", metadata={"file": "api.md", "heading": "Slow"}),
]


class FakeModel:
    def __init__(self, reply: CitedAnswer) -> None:
        self.reply = reply
        self.prompt = ""

    def with_structured_output(self, schema: type) -> RunnableLambda:
        assert schema is CitedAnswer
        return RunnableLambda(self._answer)

    def _answer(self, prompt: Any) -> CitedAnswer:
        self.prompt = prompt.to_messages()[-1].text
        return self.reply


def ask(citations: list[int]) -> tuple[RagAnswer, FakeModel]:
    model = FakeModel(CitedAnswer(answer="Do this [1]", citations=citations, covered=bool(citations)))
    return build_rag_chain(RunnableLambda(lambda question: CHUNKS), model).invoke("Why {slow}?"), model


def test_model_receives_the_question_and_the_numbered_excerpts() -> None:
    _, model = ask([1])
    assert '<excerpt number="1" file="redis.md">\nredis > Full\n\nRestart {it}\n</excerpt>' in model.prompt
    assert '<excerpt number="2" file="api.md">' in model.prompt
    assert model.prompt.endswith("Question: Why {slow}?")


@pytest.mark.parametrize(
    ("citations", "sources"),
    [
        ([2, 1, 2], [Source(1, "redis.md", "Full"), Source(2, "api.md", "Slow")]),
        ([0, -1, 3, 2], [Source(2, "api.md", "Slow")]),  # numbers that do not exist
        ([], []),
    ],
)
def test_sources_are_only_excerpts_that_exist(citations: list[int], sources: list[Source]) -> None:
    result, _ = ask(citations)
    assert result.text == "Do this [1]"
    assert result.sources == sources
    assert result.covered is bool(citations)
    assert result.chunks == CHUNKS
