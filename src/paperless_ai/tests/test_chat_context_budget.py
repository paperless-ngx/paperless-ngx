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

    def test_long_documents_are_limited_to_their_best_passage(self) -> None:
        docs = DocumentFactory.create_batch(
            chat.CHAT_MAX_LONG_DOCUMENTS + 1,
            content=LONG,
        )
        nodes = [
            passage(doc, f"{rank} of {i}")
            for rank in ("best", "second")
            for i, doc in enumerate(docs)
        ]

        selected = chat._fill_context(Document.objects.all(), nodes, 1000)

        assert texts(selected) == [
            f"best of {i}" for i in range(chat.CHAT_MAX_LONG_DOCUMENTS)
        ]

    def test_single_long_document_gets_more_passages(self) -> None:
        doc = DocumentFactory.create(content=LONG)
        nodes = [passage(doc, f"passage {i}") for i in range(3)]

        selected = chat._fill_context(
            Document.objects.filter(pk=doc.pk),
            nodes,
            1000,
        )

        assert texts(selected) == ["passage 0", "passage 1", "passage 2"]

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
class TestChatRetrievalSettings:
    @pytest.mark.parametrize(
        ("budget", "prefix", "expected_top_k", "expected_text"),
        [
            pytest.param(0, "", chat.CHAT_RETRIEVER_TOP_K, "part", id="defaults"),
            pytest.param(
                1000,
                "query: ",
                chat.CHAT_BUDGET_CANDIDATES,
                "part of the document",
                id="budget-and-prefix",
            ),
        ],
    )
    def test_settings_reach_the_retriever_but_not_the_llm(
        self,
        temp_llm_index_dir,
        mock_embed_model,
        mocker: pytest_mock.MockerFixture,
        settings: SettingsWrapper,
        budget: int,
        prefix: str,
        expected_top_k: int,
        expected_text: str,
    ) -> None:
        """
        GIVEN:
            - A context budget and a query prefix, set or left at their defaults
        WHEN:
            - A question is asked
        THEN:
            - Only the search uses the prefix, the LLM gets the plain question
            - The budget sets the number of candidates and the text passed on
        """
        settings.LLM_CHAT_CONTEXT_CHARS = budget
        settings.LLM_EMBEDDING_QUERY_PREFIX = prefix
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
        retriever_class.return_value.retrieve.assert_called_once_with(
            f"{prefix}question?",
        )
        question, nodes = synthesizer.asynthesize.await_args.args
        assert question == "question?"
        assert texts(nodes) == [expected_text]


@pytest.mark.parametrize(
    "build_prompt",
    [chat._build_chat_prompt, chat._build_refine_prompt],
)
def test_chat_instructions_are_added_with_escaped_braces(build_prompt) -> None:
    assert "Additional instructions" not in build_prompt(None)

    prompt = build_prompt(None, "Use {curly} braces.")

    assert "Additional instructions:\nUse {{curly}} braces.\n" in prompt
