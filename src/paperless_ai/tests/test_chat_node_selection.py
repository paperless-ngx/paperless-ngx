"""Chat keeps the best passages and adds the best passage of further documents while
everything fits into a single LLM call."""

from __future__ import annotations

from types import SimpleNamespace

from llama_index.core.llms import MockLLM
from llama_index.core.schema import NodeWithScore
from llama_index.core.schema import TextNode

from paperless_ai.chat import CHAT_MAX_DOCUMENTS
from paperless_ai.chat import CHAT_RETRIEVER_TOP_K
from paperless_ai.chat import _select_nodes


def _nodes(document_ids: list[int], words: int = 10) -> list[NodeWithScore]:
    return [
        NodeWithScore(
            node=TextNode(
                id_=f"node-{rank}",
                text=" ".join(["word"] * words),
                metadata={"document_id": str(document_id)},
            ),
            score=1 - rank / 1000,
        )
        for rank, document_id in enumerate(document_ids)
    ]


def _select(nodes: list[NodeWithScore], context_size: int = 8192) -> list[str]:
    selected = _select_nodes(
        nodes,
        "What is this?",
        config=SimpleNamespace(llm_context_size=context_size),
        llm=MockLLM(),
        output_language=None,
    )
    return [node.node.node_id for node in selected]


class TestSelectNodes:
    def test_further_documents_add_their_best_passage_once(self) -> None:
        """
        GIVEN five best passages from one document
        WHEN further passages of that and of other documents follow
        THEN only the first passage of each other document is added
        """
        selected = _select(_nodes([1, 1, 1, 1, 1, 1, 2, 2, 3]))

        assert selected == [f"node-{rank}" for rank in (0, 1, 2, 3, 4, 6, 8)]

    def test_number_of_documents_is_limited(self) -> None:
        """
        GIVEN short passages from more documents than the limit
        WHEN they would all fit into the context window
        THEN the limit still applies
        """
        selected = _select(_nodes(list(range(50))))

        assert len(selected) == CHAT_MAX_DOCUMENTS

    def test_further_documents_stop_below_the_context_size(self) -> None:
        """
        GIVEN passages of about 900 tokens
        WHEN the context window is larger
        THEN more documents are added, but not as many as the limit
        """
        nodes = _nodes(list(range(50)), words=900)

        small = _select(nodes, context_size=8192)
        large = _select(nodes, context_size=16384)

        assert CHAT_RETRIEVER_TOP_K <= len(small) < len(large) < CHAT_MAX_DOCUMENTS

    def test_best_passages_are_kept_when_they_do_not_fit(self) -> None:
        """
        GIVEN a context window too small for the best passages
        WHEN passages are selected
        THEN the best passages are kept and nothing is added
        """
        selected = _select(_nodes(list(range(50)), words=900), context_size=2048)

        assert len(selected) == CHAT_RETRIEVER_TOP_K
