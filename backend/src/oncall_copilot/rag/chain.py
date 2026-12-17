"""Answer a question from the runbooks, with citations.

This is the simplest design: it always searches one time and then calls the model one time. Try it with
`python -m oncall_copilot.rag.chain "your question"`.
"""

import argparse
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda, RunnablePassthrough
from pydantic import BaseModel, Field

from oncall_copilot.config import get_settings
from oncall_copilot.llm import chat_model
from oncall_copilot.rag.index import LocalEmbeddings, open_index

CHUNKS_PER_SEARCH = 5

PROMPT = ChatPromptTemplate(
    [
        (
            "system",
            """\
You help on-call engineers during an incident. Answer the question only from the runbook excerpts.

- Give the steps in the order of the runbook, with their conditions and limits. Copy commands exactly. If
  the excerpts give no command for a step, write the step without one.
- If the excerpts say not to do something that the engineer asks for or could try, say this first.
- You cannot see the current state of the services. If the correct procedure depends on it, tell the engineer what to
  check, and give the procedure for each result.
- After each statement, write the number of the excerpt that supports it, for example [2]. Put the same numbers in
  `citations`.
- If the excerpts do not contain the answer, set `covered` to false and say that the runbooks do not cover the question.
  You can add who to escalate to, if an excerpt says it. Do not answer from general knowledge.
- Be short. The engineer has little time.""",
        ),
        ("human", "<excerpts>\n{excerpts}\n</excerpts>\n\nQuestion: {question}"),
    ]
)


class CitedAnswer(BaseModel):
    """The answer to the engineer."""

    answer: str = Field(description="The answer, with excerpt numbers such as [2] after each statement")
    citations: list[int] = Field(description="The numbers of the excerpts that support the answer")
    covered: bool = Field(description="True if the excerpts contain the answer to the question itself")


@dataclass(frozen=True)
class Source:
    number: int
    file: str
    heading: str


@dataclass(frozen=True)
class RagAnswer:
    text: str
    covered: bool
    """False if the runbooks do not contain the answer. There can still be sources, for example for the escalation."""
    sources: list[Source]
    chunks: list[Document]
    """All the excerpts that the model received."""


def build_answer_step(model: BaseChatModel) -> Runnable[dict, RagAnswer]:
    """Return the step that changes {"question", "chunks"} into an answer."""
    generate = PROMPT | model.with_structured_output(CitedAnswer)
    return (
        RunnablePassthrough.assign(excerpts=lambda data: format_excerpts(data["chunks"]))
        | RunnablePassthrough.assign(reply=generate)
        | RunnableLambda(lambda data: _with_sources(data["reply"], data["chunks"]))
    )


def build_rag_chain(retriever: Runnable[str, list[Document]], model: BaseChatModel) -> Runnable[str, RagAnswer]:
    return {"question": RunnablePassthrough(), "chunks": retriever} | build_answer_step(model)


def open_retriever() -> Runnable[str, list[Document]]:
    """Return the search of the runbook index that the settings select."""
    index = open_index(get_settings().runbook_index_dir, LocalEmbeddings())
    return index.as_retriever(search_kwargs={"k": CHUNKS_PER_SEARCH})


def format_excerpts(chunks: list[Document]) -> str:
    return "\n\n".join(
        f'<excerpt number="{number}" file="{chunk.metadata["file"]}">\n{chunk.page_content}\n</excerpt>'
        for number, chunk in enumerate(chunks, 1)
    )


def _with_sources(reply: CitedAnswer, chunks: list[Document]) -> RagAnswer:
    # The model gives only numbers. The file names come from the index, so the model cannot invent a source.
    sources = [
        Source(number, chunks[number - 1].metadata["file"], chunks[number - 1].metadata["heading"])
        for number in sorted(set(reply.citations))
        if 1 <= number <= len(chunks)
    ]
    return RagAnswer(reply.answer, reply.covered, sources, chunks)


def print_answer(question: str, answer: RagAnswer) -> None:
    print(f"\n> {question}\n\n{answer.text}\n")
    for source in answer.sources:
        print(f"[{source.number}] {source.file}, {source.heading}")


SAMPLE_QUESTIONS = [
    "checkout-api is slow, what should I do?",
    "payments-worker is down because the provider API key expired. Can I restart it?",
    "How do I renew the TLS certificate?",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Answer questions from the runbooks.")
    parser.add_argument("question", nargs="*", help="one question. Without it, the command uses sample questions")
    args = parser.parse_args()
    try:
        chain = build_rag_chain(open_retriever(), chat_model())
    except (FileNotFoundError, ValueError) as error:
        parser.exit(1, f"{error}\n")

    for question in [" ".join(args.question)] if args.question else SAMPLE_QUESTIONS:
        print_answer(question, chain.invoke(question))


if __name__ == "__main__":
    main()
