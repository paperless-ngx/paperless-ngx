from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from llama_index.core.schema import NodeWithScore
from llama_index.core.schema import TextNode

from documents.models import Document
from paperless_ai import chat
from paperless_ai.tests.test_chat import collect
from paperless_ai.tests.test_chat import fake_response_stream
from paperless_testing.factories import DocumentFactory

if TYPE_CHECKING:
    import pytest_mock
    from pytest_django.fixtures import SettingsWrapper


LONG = "x" * (chat.CHAT_WHOLE_DOCUMENT_CHARS + 1)


def passage(document: Document, text: str) -> NodeWithScore:
    return NodeWithScore(
        node=TextNode(text=text, metadata={"document_id": str(document.pk)}),
        score=0.5,
    )


def texts(nodes: list[NodeWithScore]) -> list[str]:
    return [node.node.text for node in nodes]


@pytest.mark.django_db
class TestFillContext:
    def test_short_document_is_passed_whole_and_only_once(self) -> None:
        doc = DocumentFactory.create(content="first part, second part")
        DocumentFactory.create(content="other")

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(doc, "second part"), passage(doc, "first part")],
            1000,
        )

        assert texts(selected) == ["first part, second part"]
        assert selected[0].metadata["document_id"] == str(doc.pk)

    def test_every_document_comes_before_further_passages(self) -> None:
        long = DocumentFactory.create(content=LONG)
        short = DocumentFactory.create(content="short")
        nodes = [
            passage(long, "long 1"),
            passage(long, "long 2"),
            passage(short, "short"),
        ]

        selected = chat._fill_context(Document.objects.all(), nodes, 1000)

        assert texts(selected) == ["long 1", "short", "long 2"]

    def test_further_passages_stop_at_the_budget(self) -> None:
        doc = DocumentFactory.create(content=LONG)
        nodes = [passage(doc, str(i) * 40) for i in range(5)]

        selected = chat._fill_context(Document.objects.all(), nodes, 100)

        assert texts(selected) == ["0" * 40, "1" * 40]

    def test_document_over_the_budget_is_skipped_for_a_smaller_one(self) -> None:
        big = DocumentFactory.create(content="b" * 200)
        small = DocumentFactory.create(content="small")

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(big, "b"), passage(small, "small")],
            100,
        )

        assert texts(selected) == ["small"]

    def test_budget_too_small_for_any_document_keeps_the_best_passages(self) -> None:
        doc = DocumentFactory.create(content="b" * 200)
        nodes = [passage(doc, f"passage {i}") for i in range(10)]

        selected = chat._fill_context(Document.objects.all(), nodes, 1)

        assert selected == nodes[: chat.CHAT_RETRIEVER_TOP_K]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("budget", "expected_top_k", "expected_text"),
    [
        pytest.param(0, chat.CHAT_RETRIEVER_TOP_K, "part", id="default"),
        pytest.param(
            1000,
            chat.CHAT_BUDGET_CANDIDATES,
            "part of the document",
            id="budget",
        ),
    ],
)
def test_budget_sets_candidates_and_text_passed_to_the_llm(
    temp_llm_index_dir,
    mock_embed_model,
    mocker: pytest_mock.MockerFixture,
    settings: SettingsWrapper,
    budget: int,
    expected_top_k: int,
    expected_text: str,
) -> None:
    settings.LLM_CHAT_CONTEXT_CHARS = budget
    doc = DocumentFactory.create(content="part of the document")
    mocker.patch("paperless_ai.chat.AIClient")
    retriever_class = mocker.patch(
        "llama_index.core.retrievers.VectorIndexRetriever",
    )
    retriever_class.return_value.retrieve.return_value = [passage(doc, "part")]
    synthesizer = mocker.patch(
        "llama_index.core.response_synthesizers.get_response_synthesizer",
    ).return_value
    synthesizer.asynthesize = AsyncMock(
        return_value=fake_response_stream(["chunk"]),
    )

    collect(
        chat.stream_chat_with_documents(
            "question?",
            Document.objects.filter(pk=doc.pk),
        ),
    )

    assert retriever_class.call_args.kwargs["similarity_top_k"] == expected_top_k
    _, nodes = synthesizer.asynthesize.await_args.args
    assert texts(nodes) == [expected_text]
