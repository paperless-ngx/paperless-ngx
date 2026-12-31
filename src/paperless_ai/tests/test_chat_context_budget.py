from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from llama_index.core.schema import NodeWithScore
from llama_index.core.schema import TextNode

from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import Note
from paperless_ai import chat
from paperless_ai.embedding import build_llm_index_text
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


def whole(content: str) -> str:
    """The text of a document without notes and custom fields, as indexed."""
    return f"Notes: \n\nContent:\n\n{content}"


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

        assert texts(selected) == [whole("first part, second part")]
        assert selected[0].metadata["document_id"] == str(doc.pk)

    def test_short_document_is_passed_as_indexed(self) -> None:
        """
        GIVEN:
            - A document with a note, a custom field and a newer version
        WHEN:
            - It is passed whole
        THEN:
            - The text is the one in the index, with the content of the newest version
        """
        doc = DocumentFactory.create(content="old original text")
        DocumentFactory.create(
            root_document=doc,
            version_index=1,
            content="new version text",
        )
        Note.objects.create(document=doc, note="a note")
        CustomFieldInstance.objects.create(
            document=doc,
            field=CustomField.objects.create(
                name="Amount",
                data_type=CustomField.FieldDataType.STRING,
            ),
            value_text="CF-1234",
        )

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(doc, "part")],
            1000,
        )

        assert texts(selected) == [build_llm_index_text(doc)]
        assert "new version text" in texts(selected)[0]
        assert "old original text" not in texts(selected)[0]
        assert "a note" in texts(selected)[0]
        assert "CF-1234" in texts(selected)[0]

    @pytest.mark.parametrize(
        ("original", "newest", "expected"),
        [
            pytest.param("short", LONG, "part", id="newest-long"),
            pytest.param(LONG, "short", whole("short"), id="newest-short"),
        ],
    )
    def test_length_of_the_newest_version_decides(
        self,
        original: str,
        newest: str,
        expected: str,
    ) -> None:
        doc = DocumentFactory.create(content=original)
        DocumentFactory.create(root_document=doc, version_index=1, content=newest)

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(doc, "part")],
            1000,
        )

        assert texts(selected) == [expected]

    def test_long_notes_make_a_document_long(self) -> None:
        doc = DocumentFactory.create(content="short")
        Note.objects.create(document=doc, note=LONG)

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(doc, "part")],
            100_000,
        )

        assert texts(selected) == ["part"]

    def test_long_documents_are_not_loaded(self) -> None:
        long = DocumentFactory.create(content=LONG)
        short = DocumentFactory.create(content="short")

        loaded = chat._short_document_texts(
            Document.objects.all(),
            [long.pk, short.pk],
        )

        assert loaded == {short.pk: whole("short")}

    def test_best_passages_then_every_document_then_further_passages(self) -> None:
        """
        GIVEN:
            - A long document with more passages than chat uses without a budget
            - Another document which matches less well
        WHEN:
            - The budget is filled
        THEN:
            - The best passages come first, wherever they are from
            - The other document comes before further passages of the long one
        """
        long = DocumentFactory.create(content=LONG)
        short = DocumentFactory.create(content="short")
        best = [f"long {i}" for i in range(chat.CHAT_RETRIEVER_TOP_K)]
        nodes = [
            *(passage(long, text) for text in best),
            passage(long, "long further"),
            passage(short, "short"),
        ]

        selected = chat._fill_context(Document.objects.all(), nodes, 1000)

        assert texts(selected) == [*best, whole("short"), "long further"]

    def test_number_of_documents_is_capped(self) -> None:
        docs = DocumentFactory.create_batch(
            chat.CHAT_BUDGET_MAX_DOCUMENTS + 1,
            content="short",
        )

        selected = chat._fill_context(
            Document.objects.all(),
            [passage(doc, "short") for doc in docs],
            100_000,
        )

        assert [int(node.metadata["document_id"]) for node in selected] == [
            doc.pk for doc in docs[:-1]
        ]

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

        assert texts(selected) == [whole("small")]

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
            whole("part of the document"),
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
