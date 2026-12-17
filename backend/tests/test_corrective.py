from typing import Any

from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda

from oncall_copilot.rag.chain import CitedAnswer, Source
from oncall_copilot.rag.corrective import Grade, NewQuery, State, build_corrective_rag


class FakeModel:
    """Give the next grade for each search, and a fixed new query and answer."""

    def __init__(self, grades: list[bool]) -> None:
        self.grades = iter(grades)
        self.calls: list[tuple[type, str]] = []

    def with_structured_output(self, schema: type) -> RunnableLambda:
        def reply(prompt: Any) -> Any:
            self.calls.append((schema, prompt.to_messages()[-1].text))
            if schema is Grade:
                return Grade(relevant=next(self.grades))
            if schema is NewQuery:
                return NewQuery(query="checkout latency")
            return CitedAnswer(answer="Do this [1]", citations=[1], covered=True)

        return RunnableLambda(reply)


def run(grades: list[bool]) -> tuple[State, list[str], FakeModel]:
    searches = []

    def search(query: str) -> list[Document]:
        searches.append(query)
        return [Document(f"Result of {query}", metadata={"file": "api.md", "heading": f"Search {len(searches)}"})]

    model = FakeModel(grades)
    state = build_corrective_rag(RunnableLambda(search), model).invoke({"question": "cart {slow}"})
    return state, searches, model


def test_relevant_text_gives_an_answer_after_one_search() -> None:
    state, searches, model = run([True])
    assert searches == ["cart {slow}"]
    assert [schema for schema, _ in model.calls] == [Grade, CitedAnswer]
    assert state["answer"].text == "Do this [1]"
    assert state["answer"].sources == [Source(1, "api.md", "Search 1")]


def test_second_search_uses_the_new_query_but_keeps_the_question() -> None:
    state, searches, model = run([False, True])
    assert searches == ["cart {slow}", "checkout latency"]
    assert [schema for schema, _ in model.calls] == [Grade, NewQuery, Grade, CitedAnswer]
    for schema, prompt in model.calls:
        assert "Question: cart {slow}" in prompt, schema
    # The answer uses only the text of the second search.
    assert "Result of checkout latency" in model.calls[-1][1]
    assert "Result of cart" not in model.calls[-1][1]
    assert state["answer"].sources == [Source(1, "api.md", "Search 2")]


def test_workflow_stops_after_two_searches_without_an_answer_from_the_model() -> None:
    state, searches, model = run([False, False])
    assert len(searches) == 2
    assert CitedAnswer not in [schema for schema, _ in model.calls]
    assert "do not contain the answer" in state["answer"].text
    assert not state["answer"].covered
    assert state["answer"].sources == []
