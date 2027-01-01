from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

from paperless_ai.chat import _PreparedChat
from paperless_ai.chat import stream_chat_with_documents
from paperless_ai.chat_history import ChatHistoryMessage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@pytest.mark.asyncio
async def test_closing_after_a_chunk_closes_the_provider_stream() -> None:
    provider_closed = False

    async def provider_stream() -> AsyncIterator[str]:
        nonlocal provider_closed
        try:
            yield "first"
            yield "second"
        finally:
            provider_closed = True

    provider = provider_stream()

    # Like llama-index, forward chunks without closing the stream read from
    async def async_response_gen() -> AsyncIterator[str]:
        async for chunk in provider:
            yield chunk

    response_stream = MagicMock(async_response_gen=async_response_gen)
    response_stream.response_gen = provider
    synthesizer = MagicMock(asynthesize=AsyncMock(return_value=response_stream))
    references = [{"id": 1, "title": "Doc"}]

    with patch(
        "paperless_ai.chat._prepare_chat",
        return_value=_PreparedChat(synthesizer, synthesizer, [], references),
    ):
        chunks = stream_chat_with_documents("Any info?", MagicMock())
        assert await anext(chunks) == 'event: content\ndata: "first"\n\n'
        await chunks.aclose()

    assert provider_closed
    with pytest.raises(StopAsyncIteration):
        await anext(chunks)


@pytest.mark.asyncio
async def test_cancelling_during_the_rewrite_cancels_the_llm_request() -> None:
    """
    GIVEN:
        - A follow-up question whose rewrite is waiting on the LLM
    WHEN:
        - The chat is cancelled, as when the client disconnects
    THEN:
        - The LLM request is cancelled and the chat goes no further
    """
    rewrite_started = asyncio.Event()
    rewrite_cancelled = False

    async def acomplete(_prompt: str) -> None:
        nonlocal rewrite_cancelled
        rewrite_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            rewrite_cancelled = True
            raise

    client = MagicMock()
    client.llm.acomplete = acomplete
    client.settings.llm_context_size = 8192

    with (
        patch("paperless_ai.chat._prepare_rewrite", return_value=client),
        patch("paperless_ai.chat._prepare_chat") as prepare_chat,
    ):
        chunks = stream_chat_with_documents(
            "How much was it?",
            MagicMock(),
            history=(ChatHistoryMessage(role="user", content="Which invoice?"),),
        )
        chat_task = asyncio.ensure_future(anext(chunks))
        await asyncio.wait_for(rewrite_started.wait(), timeout=10)
        chat_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await chat_task

    assert rewrite_cancelled
    prepare_chat.assert_not_called()
