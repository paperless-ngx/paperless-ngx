---
title: AI Features
---

# AI features {#ai-features}

Paperless-ngx includes a set of optional features backed by a large language model
(LLM): AI-assisted suggestions, similar-document retrieval, and a document chat. They
are **off by default** and never replace the built-in, non-LLM
[matching and suggestions](matching.md#matching).

!!! warning

    Enabling these features sends document content (and metadata) to the LLM backend you
    configure. If that backend is a remote/hosted provider, your documents leave your
    server and may incur usage charges. Consider the privacy implications before enabling,
    and prefer a local backend (Ollama, or a self-hosted OpenAI-compatible gateway) if that
    matters to you.

All AI settings can be supplied as `PAPERLESS_AI_*` environment variables (see
[configuration](configuration.md#ai)) or set in the web UI under
**Administration > Configuration**; the database value takes precedence over the
environment.

## Enabling the AI features

At a minimum you need to enable AI and choose an LLM backend:

- [`PAPERLESS_AI_ENABLED`](configuration.md#PAPERLESS_AI_ENABLED) — master switch.
- [`PAPERLESS_AI_LLM_BACKEND`](configuration.md#PAPERLESS_AI_LLM_BACKEND) — `ollama`
  (runs locally) or `openai-like` (OpenAI itself or any OpenAI-compatible API).
- [`PAPERLESS_AI_LLM_MODEL`](configuration.md#PAPERLESS_AI_LLM_MODEL), and for
  `openai-like` usually [`PAPERLESS_AI_LLM_API_KEY`](configuration.md#PAPERLESS_AI_LLM_API_KEY)
  and/or [`PAPERLESS_AI_LLM_ENDPOINT`](configuration.md#PAPERLESS_AI_LLM_ENDPOINT). Ollama
  requires `PAPERLESS_AI_LLM_ENDPOINT` pointing at your Ollama server.

See the community-maintained wiki page on
[choosing AI models](https://github.com/paperless-ngx/paperless-ngx/wiki/AI-Model-Recommendations)
for suggested generation and embedding models.

## AI-assisted suggestions

With AI enabled, Paperless-ngx can suggest a title, tags, correspondent, document type,
storage path and dates by sending the document to the LLM using the "Suggest" button on the document
detail page. You can choose which type of suggestions are requested by default under Settings >
Documents, either ML (classifier-based) suggestions, AI suggestions, or both. When both are requested
the results are combined.

Suggestions are requested automatically when you open a document that carries an inbox tag
unless "Automatically request suggestions for inbox documents" under Settings > Documents is disabled.

Administrators can guide suggestions under **Administration > Configuration > AI Settings**
using [Additional instructions for AI suggestions](configuration.md#PAPERLESS_AI_LLM_ADDITIONAL_INSTRUCTIONS).
For example, ask the model to omit dates from titles. To specify a different convention for
invoices, add instructions to an [Apply AI Suggestions](workflows.md#workflow-action-apply-ai-suggestions)
workflow action that matches invoices.

Suggestion output language can be steered with [`PAPERLESS_AI_LLM_OUTPUT_LANGUAGE`](configuration.md#PAPERLESS_AI_LLM_OUTPUT_LANGUAGE)
(otherwise it follows the user's UI language).

AI suggestions can also be applied without review using a [workflow action](workflows.md#workflow-action-apply-ai-suggestions).

## The LLM index (RAG) and similar documents

Setting an embedding backend turns on the **LLM index**, a vector index of your documents
that enables Retrieval-Augmented Generation (RAG). When enabled, suggestions are grounded
in similar existing documents, and the document chat can retrieve relevant context.

Enable it by setting
[`PAPERLESS_AI_LLM_EMBEDDING_BACKEND`](configuration.md#PAPERLESS_AI_LLM_EMBEDDING_BACKEND)
(`huggingface` for fully-local embeddings, or `ollama` / `openai-like`). By default, the main
LLM API key and endpoint are used, but an optional embedding-specific [API key](configuration.md#PAPERLESS_AI_LLM_EMBEDDING_API_KEY)
and [endpoint](configuration.md#PAPERLESS_AI_LLM_EMBEDDING_ENDPOINT) can be configured.

The index is only built when AI is enabled **and** an embedding backend is set.

The index is updated automatically on a schedule controlled by
[`PAPERLESS_LLM_INDEX_TASK_CRON`](configuration.md#PAPERLESS_LLM_INDEX_TASK_CRON) (daily by
default), and can be rebuilt or compacted manually — see
[Managing the LLM index](management-commands.md#llm-index).

!!! note

    Local embeddings via `huggingface` download the embedding model on first use into the
    Paperless data directory. The first run therefore needs network access and some disk
    space.

## Document chat

With the LLM index enabled, you can ask questions about your documents using the chat button
in the top toolbar. If you have a document open, chat sticks to that one, otherwise it
searches everything you have access to. Answers link to the documents they came from.

Follow-up questions work too: ask "Who fixed the car?" and then just "How much was it?".
Opening a different document or clicking "New chat" starts over. Your earlier chats stay in
the list to look back at, but they aren't saved, so they're gone once you reload the page.

By default the LLM sees the five best matching passages. If answers miss details that are in your
documents, set a [chat context budget](configuration.md#PAPERLESS_AI_LLM_CHAT_CONTEXT_CHARS) to
send more text, including short documents as a whole. You can also add
[instructions for chat answers](configuration.md#PAPERLESS_AI_LLM_CHAT_INSTRUCTIONS).

## AI Security notes

- Document content is passed to the LLM as **untrusted data**.
- By default Paperless-ngx allows AI endpoints that resolve to private/loopback addresses
  (for local backends). Set
  [`PAPERLESS_AI_LLM_ALLOW_INTERNAL_ENDPOINTS`](configuration.md#PAPERLESS_AI_LLM_ALLOW_INTERNAL_ENDPOINTS)
  to `false` to block them.
