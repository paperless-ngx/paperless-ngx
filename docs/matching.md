---
title: Matching
description: Automatically assign tags, correspondents, document types and storage paths, using matching rules or machine learning trained on your own documents.
---

# Matching {#matching}

Paperless can automatically assign tags, correspondents, document types, and storage paths to new documents based on their text. For example,
if you have a tag called `Home Utility` with the match `bc hydro` and the algorithm _Exact_, paperless will assign it to any new document
that contains the text `bc hydro`.

The matching settings are part of each tag, correspondent, document type, and storage path. Matching ignores upper and lower case by default.

| Algorithm              | Matches documents that contain                                                                                          |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| **None**               | Nothing, matching is disabled                                                                                           |
| **Any**                | Any of the words in the match                                                                                           |
| **All**                | All of the words in the match, in any order                                                                             |
| **Exact**              | The match exactly as provided                                                                                           |
| **Regular expression** | Text matching the regular expression                                                                                    |
| **Fuzzy**              | Text similar to the match, using a [partial ratio](https://rapidfuzz.github.io/RapidFuzz/Usage/fuzz.html#partial-ratio) |
| **Auto**               | Learned from your existing documents, see [below](#automatic-matching)                                                  |

With _Any_ or _All_, enclose terms that consist of multiple words in double quotes. For example, `"Bank of America" BofA` with _Any_ will match documents
that contain either "Bank of America" or "BofA", but not "Bank of South America".

New or changed rules only apply to new documents. To apply them to existing documents, use the
[document retagger](management-commands.md#retagger).

## Automatic matching {#automatic-matching}

The _Auto_ algorithm learns when to assign tags, correspondents, document types, and storage paths from how you have already
assigned them to existing documents. It uses a neural network under the hood, which runs locally and does not send your data anywhere.

For example, if all your bank statements are tagged with "bofa123" and this tag is set to _Auto_, paperless will learn when to assign it.

There are a couple caveats you need to keep in mind:

- Changes to your documents are not immediately reflected. The neural network is trained once each hour by default, see
  [`PAPERLESS_TRAIN_TASK_CRON`](configuration.md#PAPERLESS_TRAIN_TASK_CRON).
- Documents with an inbox tag are ignored, so that paperless only learns from documents which you have already checked.
- There has to be a correlation between the item and the text of the document. Your bank statements usually contain your account
  number and the name of the bank, so this works well. However, tags such as "TODO" cannot be automatically assigned.
- It needs a reasonable number of documents. If one out of a thousand documents has the correspondent "Very obscure web shop I
  bought something five years ago", it will probably not be assigned automatically. The more documents, the better.
- It also needs documents where an item does not apply. If all your documents are either from "Webshop" or "Bank", one of these will be
  assigned to ANY new document.
