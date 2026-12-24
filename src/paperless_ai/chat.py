import json
import logging
from collections.abc import AsyncIterator
from collections.abc import Sequence
from contextlib import aclosing
from typing import TYPE_CHECKING
from typing import Literal
from typing import NamedTuple

from asgiref.sync import sync_to_async
from django.db import connections
from django.db.models import QuerySet

from documents.models import Document
from paperless.config import AIConfig
from paperless_ai.chat_history import MAX_CHAT_HISTORY_MESSAGE_LENGTH
from paperless_ai.chat_history import ChatHistoryMessage
from paperless_ai.client import AIClient
from paperless_ai.db import db_connection_released
from paperless_ai.indexing import document_id_filters
from paperless_ai.indexing import exclude_document_ids_filter
from paperless_ai.indexing import get_rag_prompt_helper
from paperless_ai.indexing import load_or_build_index
from paperless_ai.indexing import read_store
from paperless_ai.prompts.context import ChatCondensePromptContext
from paperless_ai.prompts.context import ChatQaPromptContext
from paperless_ai.prompts.context import ChatRefinePromptContext
from paperless_ai.prompts.render import render_prompt

if TYPE_CHECKING:
    from llama_index.core.llms import LLM
    from llama_index.core.response_synthesizers import BaseSynthesizer
    from llama_index.core.schema import NodeWithScore

logger = logging.getLogger("paperless_ai.chat")

CHAT_ERROR_MESSAGE = "Sorry, something went wrong while generating a response."
CHAT_NO_CONTENT_MESSAGE = "Sorry, I couldn't find any content to answer your question."
CHAT_RETRIEVER_TOP_K = 5
MAX_CHAT_REFERENCES = CHAT_RETRIEVER_TOP_K
# Assistant answers are cut to their opening before the rewrite: the subject a
# follow-up refers to is almost always stated there, and the rest only costs
# context.
CONDENSE_ASSISTANT_MESSAGE_LENGTH = 500
# Room left for the rewritten question, which is one short line.
CONDENSE_NUM_OUTPUT = 256


def _build_chat_prompt(output_language: str | None) -> str:
    return render_prompt(ChatQaPromptContext(output_language=output_language))


def _build_refine_prompt(output_language: str | None) -> str:
    return render_prompt(
        ChatRefinePromptContext(output_language=output_language),
    )


def _build_condense_prompt(
    question: str,
    history: Sequence[ChatHistoryMessage],
) -> str:
    return render_prompt(
        ChatCondensePromptContext(history=tuple(history), question=question),
    )


def _trim_history_for_condense(
    question: str,
    history: Sequence[ChatHistoryMessage],
    context_size: int,
) -> list[ChatHistoryMessage]:
    """Shorten assistant answers, then drop the oldest messages until the
    rewrite prompt fits the context window with room for the output."""
    from llama_index.core.utils import get_tokenizer

    tokenizer = get_tokenizer()
    trimmed = [
        ChatHistoryMessage(
            role=message.role,
            content=message.content[:CONDENSE_ASSISTANT_MESSAGE_LENGTH],
        )
        if message.role == "assistant"
        else message
        for message in history
    ]
    budget = context_size - CONDENSE_NUM_OUTPUT
    while (
        trimmed and len(tokenizer(_build_condense_prompt(question, trimmed))) > budget
    ):
        trimmed.pop(0)
    return trimmed


async def _condense_question(
    llm: "LLM",
    question: str,
    history: Sequence[ChatHistoryMessage],
    context_size: int,
) -> str:
    """Rewrite a follow-up into a standalone question, so retrieval and the
    answer can find what it refers to. Falls back to the question as asked
    when there is no usable history or the rewrite fails."""
    trimmed = await sync_to_async(_trim_history_for_condense)(
        question,
        history,
        context_size,
    )
    if not trimmed:
        return question

    try:
        # Awaited so that a disconnect cancels the LLM request
        response = await llm.acomplete(_build_condense_prompt(question, trimmed))
    except Exception as e:
        logger.warning("Failed to rewrite chat follow-up question: %s", e)
        return question

    condensed = response.text.strip()
    if len(condensed) >= 2 and condensed[0] == condensed[-1] and condensed[0] in "\"'":
        condensed = condensed[1:-1].strip()
    # An empty reply is no better than the question as asked
    if not condensed or len(condensed) > MAX_CHAT_HISTORY_MESSAGE_LENGTH:
        return question
    logger.debug("Rewrote chat question %r as %r", question, condensed)
    return condensed


def _build_document_reference(
    document: Document,
    title: str | None = None,
) -> dict[str, int | str]:
    return {
        "id": document.pk,
        "title": title or document.title or document.filename,
    }


def _permitted_documents_filter(store, permitted_ids: set[int]):
    """Scope retrieval to ``permitted_ids`` using whichever of an inclusion or
    exclusion list is shorter, since a long inclusion list is much slower for
    the vector store than a long exclusion list."""
    denied_ids = store.indexed_document_ids() - permitted_ids
    if len(permitted_ids) <= len(denied_ids):
        return document_id_filters(str(pk) for pk in permitted_ids)
    return exclude_document_ids_filter(str(pk) for pk in denied_ids)


def _get_document_references(
    documents: QuerySet[Document],
    top_nodes: list,
) -> list[dict[str, int | str]]:
    candidate_ids: set[int] = set()
    for node in top_nodes:
        try:
            candidate_ids.add(int(node.metadata["document_id"]))
        except (KeyError, TypeError, ValueError):  # pragma: no cover
            continue

    if not candidate_ids:
        return []

    allowed_documents = {doc.pk: doc for doc in documents.filter(pk__in=candidate_ids)}

    references: list[dict[str, int | str]] = []
    seen_document_ids: set[int] = set()

    for node in top_nodes:
        try:
            document_id = int(node.metadata["document_id"])
        except (KeyError, TypeError, ValueError):  # pragma: no cover
            continue

        if document_id in seen_document_ids or document_id not in allowed_documents:
            continue

        seen_document_ids.add(document_id)
        document = allowed_documents[document_id]
        references.append(
            _build_document_reference(document, node.metadata.get("title")),
        )

        if len(references) >= MAX_CHAT_REFERENCES:  # pragma: no cover
            break

    return references


def _chat_event(event: Literal["content", "references", "error"], data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def stream_chat_with_documents(
    query_str: str,
    documents: QuerySet[Document],
    *,
    unrestricted: bool = False,
    output_language: str | None = None,
    history: Sequence[ChatHistoryMessage] = (),
) -> AsyncIterator[str]:
    try:
        async with aclosing(
            _stream_chat_with_documents(
                query_str,
                documents,
                unrestricted=unrestricted,
                output_language=output_language,
                history=history,
            ),
        ) as chunks:
            async for chunk in chunks:
                yield chunk
    except Exception as e:
        logger.exception("Failed to stream document chat response: %s", e)
        yield _chat_event("error", CHAT_ERROR_MESSAGE)


async def _stream_chat_with_documents(
    query_str: str,
    documents: QuerySet[Document],
    *,
    unrestricted: bool = False,
    output_language: str | None = None,
    history: Sequence[ChatHistoryMessage] = (),
) -> AsyncIterator[str]:
    client: AIClient | None = None
    if history:
        client = await sync_to_async(_prepare_rewrite)(documents)
        if client is None:
            yield _chat_event("content", CHAT_NO_CONTENT_MESSAGE)
            return
        query_str = await _condense_question(
            client.llm,
            query_str,
            history,
            client.settings.llm_context_size,
        )

    prepared = await sync_to_async(_prepare_chat)(
        query_str,
        documents,
        unrestricted=unrestricted,
        output_language=output_language,
        client=client,
    )
    if prepared is None:
        yield _chat_event("content", CHAT_NO_CONTENT_MESSAGE)
        return

    logger.debug("Document chat query: %s", query_str)
    try:
        first_chunk, chunks, provider_stream = await _start_answer(
            prepared.synthesizer,
            query_str,
            prepared.top_nodes,
        )
    except Exception as e:
        if not _is_bad_request(e):
            raise
        logger.warning(
            "The LLM server rejected the prompt (%s). Retrying with smaller "
            "prompts. Set PAPERLESS_AI_LLM_CONTEXT_SIZE to the context size the "
            "LLM server actually uses to avoid the extra request.",
            e,
        )
        first_chunk, chunks, provider_stream = await _start_answer(
            prepared.fallback_synthesizer,
            query_str,
            prepared.top_nodes,
        )

    # llama-index forwards chunks without closing what it reads from, so own
    # the provider stream here. Exit order closes the forwarder, then the
    # provider stream, so a disconnect releases the LLM request immediately.
    async with aclosing(provider_stream), aclosing(chunks):
        if first_chunk is not None:
            yield _chat_event("content", first_chunk)
        async for chunk in chunks:
            yield _chat_event("content", chunk)

    if prepared.references:
        yield _chat_event("references", prepared.references)


class _PreparedChat(NamedTuple):
    synthesizer: "BaseSynthesizer"
    # Packs the retrieved chunks by the embedding chunk size, as chat did before
    # it filled the context window. Used when the server rejects the larger prompt.
    fallback_synthesizer: "BaseSynthesizer"
    top_nodes: list["NodeWithScore"]
    references: list[dict[str, int | str]]


def _is_bad_request(exc: Exception) -> bool:
    return getattr(exc, "status_code", None) == 400


async def _start_answer(
    synthesizer: "BaseSynthesizer",
    query_str: str,
    top_nodes: list["NodeWithScore"],
) -> tuple[str | None, AsyncIterator[str], AsyncIterator[str]]:
    """Begin the answer and pull its first chunk, so a server rejecting the prompt
    surfaces here, before anything has been streamed to the user. Also returns the
    provider stream, which the caller must close."""
    response_stream = await synthesizer.asynthesize(query_str, top_nodes)
    chunks = response_stream.async_response_gen()
    return await anext(chunks, None), chunks, response_stream.response_gen


def _build_synthesizer(
    config: AIConfig,
    llm: "LLM",
    output_language: str | None,
    *,
    chunk_size: int,
) -> "BaseSynthesizer":
    from llama_index.core.prompts import PromptTemplate
    from llama_index.core.response_synthesizers import get_response_synthesizer

    return get_response_synthesizer(
        llm=llm,
        prompt_helper=get_rag_prompt_helper(
            chunk_size=chunk_size,
            context_size=config.llm_context_size,
        ),
        text_qa_template=PromptTemplate(template=_build_chat_prompt(output_language)),
        refine_template=PromptTemplate(
            template=_build_refine_prompt(output_language),
        ),
        streaming=True,
    )


def _prepare_rewrite(documents: QuerySet[Document]) -> AIClient | None:
    """The blocking setup for rewriting a follow-up question. Returns None when
    there are no documents to ask about, so no LLM request is spent on it."""
    if not documents.exists():
        return None
    client = AIClient()
    # Don't pin the pooled DB connection for the LLM round trip. See #12976.
    connections.close_all()
    return client


def _prepare_chat(
    query_str: str,
    documents: QuerySet[Document],
    *,
    unrestricted: bool,
    output_language: str | None,
    client: AIClient | None = None,
) -> _PreparedChat | None:
    """Everything before the answer streams, all of it blocking: ORM queries,
    the index read lock and its thread-bound sqlite connection, the query
    embedding, and building the LLM client. Returns None when there is no
    content to answer from.
    """
    if not documents.exists():
        return None

    from llama_index.core.retrievers import VectorIndexRetriever

    config = AIConfig()
    permitted_ids: set[int] | None = None
    if unrestricted:
        # Exclude trashed ids (usually few) rather than send every permitted
        # id on each query. Trashed documents stay indexed until permanent
        # deletion (post_delete, not trash), so must be excluded explicitly.
        trashed_ids = Document.deleted_objects.values_list("pk", flat=True)
        filters = exclude_document_ids_filter(str(pk) for pk in trashed_ids)
    else:
        permitted_ids = set(documents.values_list("pk", flat=True))

    # Hold the shared read lock only while reading the index, so the compaction
    # swap cannot replace the database file while this connection is open.
    with read_store() as store:
        if permitted_ids is not None:
            filters = _permitted_documents_filter(store, permitted_ids)
        index = load_or_build_index(config, store)
        retriever = VectorIndexRetriever(
            index=index,
            similarity_top_k=CHAT_RETRIEVER_TOP_K,
            filters=filters,
        )

        # Slow query-embedding + vector search; no Django ORM access happens
        # during it, so release the pooled DB connection for its duration. See
        # #12976.
        with db_connection_released():
            top_nodes = retriever.retrieve(query_str)

    if permitted_ids is not None:
        # An exclusion filter fails open for a document indexed after the
        # permitted set was read, so drop anything not explicitly permitted.
        top_nodes = [
            node
            for node in top_nodes
            if int(node.metadata["document_id"]) in permitted_ids
        ]

    if not top_nodes:
        logger.warning("No nodes found for the given documents.")
        return None

    references = _get_document_references(documents, top_nodes)

    client = client or AIClient()
    # Chunk size limit equal to the context size lets llama_index pack the retrieved
    # chunks into as few LLM calls as the window allows, instead of one call per
    # embedding-sized chunk.
    synthesizer = _build_synthesizer(
        config,
        client.llm,
        output_language,
        chunk_size=config.llm_context_size,
    )
    fallback_synthesizer = _build_synthesizer(
        config,
        client.llm,
        output_language,
        chunk_size=config.llm_embedding_chunk_size,
    )

    # No ORM access happens while the answer streams, so hand the pooled DB
    # connection back now rather than pin it for the whole stream. See #12976.
    connections.close_all()

    return _PreparedChat(synthesizer, fallback_synthesizer, top_nodes, references)
