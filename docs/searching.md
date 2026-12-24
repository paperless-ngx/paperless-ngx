---
title: Searching
---

# Searching {#basic-usage_searching}

## Global search

The top search bar in the web UI performs a "global" search of the various
objects Paperless-ngx uses, including documents, tags, workflows, etc. Only
objects for which the user has appropriate permissions are returned. For
documents, if there are < 3 results, "advanced" search results (which use
the document index) will also be included. This can be disabled under settings.

## Document searches

Paperless offers an extensive searching mechanism that is designed to
allow you to quickly find a document you're looking for (for example,
that thing that just broke and you bought a couple months ago, that
contract you signed 8 years ago).

When you search paperless for a document, it tries to match this query
against your documents. Paperless will look for matching documents by
inspecting their content, title, correspondent, type, and tags. Paperless
returns a scored list of results, so that documents matching your query
better will appear further up in the search results. Notes and custom field
values can be searched using the advanced search syntax described below.

By default, paperless returns only documents which contain all words
typed in the search bar. A few things to know about how matching works:

- **Word-order-independent**: "invoice unpaid" and "unpaid invoice" return the same results.
- **Accent-insensitive**: searching `resume` also finds `résumé`, `cafe` finds `café`.
- **Separator-agnostic**: punctuation and separators are stripped during indexing, so
  searching a partial number like `1312` finds documents containing `A-1312/B`.

Paperless also offers advanced search syntax if you want to drill down further.

### Combining terms

```
shopname AND (product1 OR product2)
invoice NOT draft
"quick brown fox"
```

- `AND`, `OR` and `NOT` must be written in capitals. Parentheses group terms.
- Terms with no operator between them are combined with `AND`.
- Quotes match an exact phrase, with the words in that order.

!!! warning

    A leading `-` does **not** exclude a term. `invoice -secret` finds documents containing both words. Use `invoice NOT secret` instead.

### Searching by field

Put a field name and a colon in front of a value to search only that field:

```
type:invoice tag:unpaid
correspondent:"acme corp"
tag:bills,unpaid
asn:[50 to 150]
checksum:9f86d081*
```

| Field                     | Searches                                 |
| ------------------------- | ---------------------------------------- |
| `title`                   | Title                                    |
| `content`                 | Text content                             |
| `correspondent`           | Correspondent                            |
| `document_type` or `type` | Document type                            |
| `storage_path` or `path`  | Storage path                             |
| `tag`                     | Tags                                     |
| `original_filename`       | File name the document was consumed with |
| `asn`                     | Archive serial number                    |
| `page_count`              | Number of pages                          |
| `num_notes`               | Number of notes                          |
| `checksum`                | Checksum of the original file            |
| `created`                 | Created date                             |
| `added`                   | When the document was added to paperless |
| `modified`                | When the document was last modified      |

- A field applies only to the word right after it. Quote multi-word values: `correspondent:"acme corp"`.
- A comma-separated `tag` list requires every listed tag, so `tag:bills,unpaid` only matches documents tagged with both.
- `asn`, `page_count` and `num_notes` are numbers. They accept ranges like `asn:[50 to 150]`, but not wildcards.
- `checksum` only matches the complete checksum, in lowercase. To search by its first few characters, add a wildcard: `checksum:9f86d081*`.
- `created`, `added` and `modified` take the values described in [Searching by date](#searching-by-date).
- Custom fields and notes have their own syntax, described [below](#searching-custom-fields).

### Wildcards

```
invoice*
title:Invoice*
20[12]?
20[!0]?
```

- `*` matches any number of characters, and `?` matches exactly one.
- `[...]` matches one character from a set or range, and `[!...]` matches one character not in it. `20[12]?` matches 2010 to 2029.
- Brackets only act as a wildcard when the value also contains a `*` or `?`. Otherwise they are searched as ordinary text. The exception is a single-character range such as `title:200[1-9]`, which is rejected with an error. Add a wildcard to use it as a pattern: `title:200[1-9]*`.

!!! note

    When a [stemmer is available](configuration.md#PAPERLESS_SEARCH_LANGUAGE) for your search language, words are indexed by their stem, so `copy*` also finds "copies". A prefix that runs past the stem can find nothing: `organizat*` misses "organization", which is stored as `organiz`. If a wildcard finds nothing, try a shorter prefix, such as `organi*`.

### Searching by date

```
added:yesterday
modified:"previous month"
created:[2005 to 2009]
added:[-1 week to now]
```

These keywords each cover a whole period, and work with or without quotes: `today`, `yesterday`, `tomorrow`, `previous week`, `this month`, `previous month`, `previous quarter`, `this year`, `previous year`.

Other supported forms:

| Example                                                 | Matches                        | Quotes   |
| ------------------------------------------------------- | ------------------------------ | -------- |
| `created:2005`, `created:2005-01`, `created:2005-03-04` | That year, month or day        | Optional |
| `added:january`                                         | That month in the current year | Optional |
| `added:"next monday"`, `added:"last monday"`            | That day                       | Required |
| `added:"12 december 2019"`                              | That day                       | Required |
| `added:"2005-01-01T00:00:00Z"`                          | That exact time                | Required |

Ranges take two bounds in square brackets, for example `created:[2005 to 2009]`. A bound can be any of the forms above, or a relative time like `-1 week`, `now-7d` or `now`. Bounds don't need quotes. If you do quote one, use single quotes (`added:['-1 week' to now]`), because double quotes are rejected.

!!! warning

    `now`, `noon`, `midnight` and relative times like `-1 week` only work as range bounds. On their own they mean a single instant, so `added:"-1 week"` finds nothing. Use `added:[-1 week to now]` instead. A bare weekday (`monday`) and spellings like `3 days ago` or `this week` are not supported at all.

### Searching custom fields

Custom field names and values are included in the full-text index, but a plain search without a field name does not look at them. Use the advanced search syntax to search by field name or value:

```
custom_fields.value:policy
custom_fields.name:"Contract Number"
custom_fields.name:Insurance custom_fields.value:policy
```

- `custom_fields.value` matches against the value of any custom field.
- `custom_fields.name` matches the name of the field (use quotes for multi-word names).
- Combine both to find documents where a specific named field contains a specific value.
- The bare `custom_fields:` prefix is shorthand for `custom_fields.value:`.

Because separators are stripped during indexing, each part of a formatted code can be searched on its own. A value stored as `A-1312/99.50` is indexed as `a`, `1312`, `99` and `50`:

```
custom_fields.value:1312
custom_fields.name:"Contract Number" custom_fields.value:1312
```

!!! note

    Custom date fields do not support relative date syntax such as `[now to 2 weeks]`. For date ranges on custom date fields, use the document list filters in the web UI.

### Searching notes

Notes are included in the full-text index, but a plain search without a field name does not look at them. Use the advanced search syntax to search by note author or content:

```
notes.user:alice
notes.note:reminder
notes.user:alice notes.note:insurance
```

The bare `notes:` prefix is shorthand for `notes.note:`.

### Searching barcodes

If [barcode contents are stored](advanced_usage.md#barcode-contents), they can be searched by
content or type, but only with a field name:

```
barcodes.value:DE89370400440532013000
barcodes.format:qrcode
barcodes:wifi barcodes:guest
```

`barcodes:` is shorthand for `barcodes.value:`. Separators are stripped, so each part of e.g.
`WIFI:S:Guest;P:secret;;` can be searched on its own.

All of these can be combined. Syntax not described here may not work as expected, and an unknown field name is searched as ordinary text.

!!! note

    Fuzzy (approximate) matching can be enabled by setting [`PAPERLESS_ADVANCED_FUZZY_SEARCH_THRESHOLD`](configuration.md#PAPERLESS_ADVANCED_FUZZY_SEARCH_THRESHOLD). When enabled, paperless also includes near-miss results, ranked below exact matches.
