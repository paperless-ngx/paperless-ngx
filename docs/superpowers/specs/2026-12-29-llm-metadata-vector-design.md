# AI index: a separate metadata vector per document

Status: rough draft. Nothing is built.

## Problem

Vector search only sees notes, custom fields and content. `build_llm_index_text()` puts those in the chunk body. Title, correspondent, document type, tags and dates live in `node.metadata` and are excluded from the embedding, so they never affect which chunks are retrieved. A chat question such as "the March electricity bill from City Power" can only match on whatever the document text happens to say.

## Goals

- Retrieval can find a document by how it is filed, not only by what its text says.
- Upgrading does not require re-embedding existing chunks. That costs money on metered embedding APIs.
- The chat model always receives document text for every document retrieved.

## Non-goals

- Changing classification suggestions. See Results: there was little to gain.
- Changing chunking, the embedding model or embedding prefixes.
- Model-specific document formats such as Gemma's `title: ... | text: ...`.

## Approaches

| Approach                                                       | What it trades                                                                                                        |
| -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Header on every chunk (title, correspondent, type, tags, date) | Simplest, and every hit carries text. Every chunk must be re-embedded, and chunks of one document become more alike.  |
| **Separate metadata vector, two-step retrieval (chosen)**      | No chunk re-embedding, one new embedding per document. Needs a new table and merge logic.                             |
| Metadata vector mixed in with the chunk rows                   | Little extra code, but a metadata hit gives the chat model no text. This happened for 44% of filing-detail questions. |

## Evaluation

One archive of 1,384 documents (6,749 chunks at 1024/200), `embeddinggemma` v1 (Q8_0, llama.cpp), 300 questions about document text and 300 using filing details, both written by Qwen3-14B. Share of questions with the right document retrieved (ranked first / in the top 5):

| Layout                    | Text questions | Filing-detail questions | Chunks to re-embed |
| ------------------------- | -------------- | ----------------------- | ------------------ |
| Current                   | 47.7 / 78.0    | 58.0 / 87.7             | none               |
| Header on every chunk     | 53.3 / 79.3    | 82.7 / 97.3             | all                |
| Metadata vector, two-step | 47.7 / 77.3    | 84.3 / 99.0             | none               |

The filing-detail gain over current is well outside chance (35 questions won, 1 lost, top 5). Differences on text questions are not distinguishable from chance. For classification neighbours, current already picks the right correspondent and type about 96% of the time and no layout moved either by more than a point.

Limits:

- Qwen saw each document's metadata when writing the filing-detail questions, which favours the new layouts. Expect a smaller gain on real questions.
- One corpus and one embedding model. The archive has no notes or custom fields.
- The two-step variant was added after the first results were seen, and was simulated by brute-force cosine similarity rather than built.

## Design

### What gets embedded

One vector per document, from `key: value` lines, omitting empty fields. This is the format that was tested:

```
title: <title>
correspondent: <name>
document type: <name>
tags: <name>, <name>
created: <date>
```

Chunk text stays exactly as it is, so existing chunk vectors stay valid.

### Storage

A second vec0 table in the same database file, one row per document, keyed by document id, holding only the id and the embedding. No node text is needed, since a match here only selects a document.

A `kind` column on the existing table was the other option. It would mean rebuilding that table to add the column, and both kinds of row would compete for the same `k`.

The new table has to be handled everywhere the chunk table is:

- upsert and delete of a document, in the same transaction as its chunks
- `drop_table()`
- compaction (`_rebuild_into()` must copy it)
- a structural schema migration that creates it, with no re-embed

### Backfill

After upgrade the table is empty, and the incremental update skips documents whose `modified` time is unchanged. `update_llm_index()` therefore needs to also embed metadata for any indexed document that has no metadata row. Cost is one short embedding per document.

Until a document has its row, retrieval must behave as it does today for that document.

### Retrieval (chat)

1. Embed the query once.
2. Search chunks and metadata vectors, both with the same permission and trash filters.
3. Score each document by its best match from either search and take the first 5 distinct documents.
4. For each, send the best-matching chunk, using a per-document filtered query for documents that only matched on metadata.

This changes one behaviour: today the 5 chunks can include several from one document, and two-step returns one per document. That matches what was measured. Whether to allow extra chunks from a strong document is open.

[2026-07-23-archive-chat-hybrid-retrieval-design.md](2026-07-23-archive-chat-hybrid-retrieval-design.md) already proposes per-document chunk lookups with a reused query embedding. The two should share that code, and whichever lands second needs a rule for merging metadata hits with lexical hits.

### Re-embedding on edits

No change. An edit that bumps `modified` re-embeds the whole document, chunks included. Splitting that so a tag change only re-embeds the metadata vector is possible later.

## Open questions

- Do real questions show the same gain? Worth checking with 15 to 20 hand-written ones before building.
- Should custom fields and notes go into the metadata vector? Untested. Long notes would need a length cap, and they would still need to stay in the chunk body unless we accept a re-embed.
- Should similar-document retrieval for classification use the metadata vectors at all? The current proposal is no.
- How are scores from the two tables compared if their distributions differ? The test compared raw cosine similarity, which worked on this corpus.

## Related small fix

`CustomFieldInstance.__str__` already returns `name : value`, and `build_llm_index_text()` prefixes the name again, so each custom field name is embedded twice. Worth fixing separately, noting that it changes chunk text.
