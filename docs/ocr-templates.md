---
title: OCR Templates
---

# OCR Templates {#ocr-templates}

OCR templates read text from fixed areas ("zones") of a document and use it to fill
[custom fields](usage.md#custom-fields), or the document's title, archive serial number or created date. They are
useful for documents that always share the same layout, such as bills from a particular utility. They allow you
to draw a zone around the account number once and choose the field it goes to, and every new bill gets its
account number filled in.

Like tags or document types, each template has a [matching algorithm](matching.md#matching) that
decides which documents it automatically applies to (or not), based on their content.

## Creating a template

1. Open **OCR Templates** under "Manage" and choose **Add Template**.
2. Give the template a name and set up its matching, for example **Any word** with the utility's name. Choose
   **None** for a template that should only ever be run manually.
3. Search for a sample document with the layout the template is for. Its pages are shown next to the template
   settings.
4. Draw zones on the document, and give each one a name that is unique within the template. A zone only reads
   a value, it does not write it anywhere yet.
5. Test the zones on the sample document to see the text each one finds and the value it reads.
6. Add a target for each field the template should fill, and choose what to write to it. See
   [Filling fields](#ocr-template-targets).

Zones are positioned relative to the sample document's page, so templates work best when the documents they
match have an identical layout. Keep the matching specific enough that it only catches documents with that
layout.

## Zone settings

- **Page**: the page the zone is on. Turn on **Last page** for zones that are always on the final page,
  regardless of how many pages a document has. If the number of pages cannot be determined, the zone is skipped.
- **OCR language**: the Tesseract languages used to read the zone. Languages other than the defaults must be
  installed, see [`PAPERLESS_OCR_LANGUAGES`](configuration.md#PAPERLESS_OCR_LANGUAGES).
- **Transform**: post-processing applied to the text, such as stripping whitespace, keeping only numbers,
  parsing a date or reading a QR code or barcode instead of text.
- **Date format**: for the "Parse date" transform and the Date value type, the format of the date using
  [Python date codes](https://docs.python.org/3/library/datetime.html#format-codes), e.g. `%d.%m.%Y`.
  Leave it empty to detect the format automatically. Numeric dates such as `08.06.2026` are then read in
  the order set by [`PAPERLESS_DATE_ORDER`](configuration.md#PAPERLESS_DATE_ORDER).
- **Validation regex**: a regular expression the whole text must match after the transform. Text that does not
  match is not used.
- **Value type**: what kind of value the zone holds, one of the types below.

The value types are:

- **Text**: the text as it is after the transform.
- **Date**: a calendar date.
- **Number**: a number, with or without decimals.
- **Money**: an amount with at most two decimals, and its currency if the zone shows one.
- **Boolean**: a yes or no value, such as `yes`, `no`, `true`, `false`, `1`, `0` or `x`.

Numbers and amounts are read in the format of the zone's first OCR language, so `1.234,56` needs a language
such as German. Draw number and money zones around the value only. Extra text in the zone, such as a label
with a digit in it, can make the value unreadable.

## Filling fields {#ocr-template-targets}

A target fills one field, and each field can have one target per template. A target gets its value in one of
two ways:

- **Zones**: the value of one zone, or of several zones combined, is written as it is. This needs no
  templating. See [Combining zones](#combining-zones).
- **Jinja template**: a short [Jinja template](https://jinja.palletsprojects.com/en/3.1.x/templates/) writes
  the value. Use this to add fixed text or to change a value on the way.

In the API, a target sets either `source_zones` (and optionally `combine_format`) or `template_text`, never
both.

Targets can fill custom fields of type text, long text, URL, date, integer, number, monetary or boolean.
Document link and select fields are not supported.

### Using a zone in several fields

Any number of targets can use the same zone. For example, a target can write the zone "Invoice date" to the
created date while a second target uses the same zone in the title. For an invoice dated April 13, 2026, this
template writes `Statement 2026-04`:

```jinja
Statement {{ zones["Invoice date"]|datetime("%Y-%m") }}
```

A Jinja template is plain text with placeholders in double curly braces. The name in quotes must match the
zone's name exactly. The part after the `|` is a filter, which changes a value before it is written. Use the Date value
type for zones you want to format with `datetime`, so that the filter gets a date it can read.

### More examples

Always use the same currency, even if the zone shows none or a different one. "Total" is a Money zone,
`.amount` is its number without the currency, and the result is for example `EUR1234.56`:

```jinja
EUR{{ zones["Total"].amount }}
```

Write the same text to every document, without using a zone:

```jinja
Monthly Statement
```

Change `MONTHLY STATEMENT` to `Monthly statement`:

```jinja
{{ zones["Heading"]|capitalize }}
```

Remove the spaces inside a value:

```jinja
{{ zones["IBAN"]|replace(" ", "") }}
```

Jinja's [built-in filters](https://jinja.palletsprojects.com/en/3.1.x/templates/#builtin-filters) are
available, and so are the `datetime`, `localize_date` and `slugify` filters described for
[storage paths](file-names.md#filename-templates). The variables of storage paths, such as the
correspondent, are not available here.

### How values are written

Dates are written as `2026-04-13`. Numbers use `.` as the decimal separator and no thousands separator, for
example `1234.56`. Amounts are written the same way after their currency code, if they have one, for example
`EUR1234.56`.

What a Jinja template writes to a date, number or monetary field must be in these formats too. If a target for a date
field changes the date to `13.04.2026` with a filter, the field is not filled. Use filters like `datetime` for
titles and text fields, and write the zone's value unchanged to a date field. To write a Money zone to a number
field, use `.amount`.

The exception is a target that names only Text zones, or whose template is only the placeholder of a Text
zone, or only a [`combine`](#combining-zones) of Text zones, with nothing around it and no filter. Its text is
read with the zone's OCR language and date format, so `1.234,56` from a German zone fills a number field. With
several zones, the settings of whichever one comes first in the template's zones are used.

### When a zone is empty

A target that names zones writes nothing for an empty zone, see [Combining zones](#combining-zones) for
several of them. In a Jinja template, the template decides what happens. Text around the zone is still
written, so `Invoice {{ zones["Number"] }}` writes the word `Invoice` without a number. To write something else
instead of the missing value:

```jinja
{{ zones["Number"]|default("Unknown") }}
```

To write the surrounding text only when the zone has a value:

```jinja
{% if zones["Number"] %}Invoice {{ zones["Number"] }}{% endif %}
```

A target that produces nothing leaves its field unchanged. The field is also left unchanged when the Jinja
template needs an actual value from the empty zone, as with `.amount` or the `datetime` filter.

An empty zone is different from a zone that fails. A zone fails when its page does not exist, its
transform finds nothing usable in the text (such as no date or no digit), its text does not match the
validation regex or its value cannot be read as the chosen type. No target that uses a failed zone writes
anything, even with `default`. Other targets are not affected.

### Combining zones {#combining-zones}

A target can name several zones. Their values are joined by spaces, or put in place of the `{Zone name}`
tokens of a combine format such as `{Start} - {End}`. If a zone is empty, the separator next to it is left
out.

Templates from earlier versions that used the **Combined value** setting, or had several zones filling one
field, were converted to such targets and work as before.

A Jinja template can do the same with `combine`, which takes the format and the list of zones:

```jinja
{{ combine("{Start} - {End}", ["Start", "End"]) }}
```

## When templates run

When a document is added, every enabled template that matches its content runs automatically, reading the
zones from the archived file, or from the original PDF or image when there is no archived file. Targets that
use no zones also apply to documents without a readable PDF or image. Templates run in name order, so if
two templates fill the same field, the first one wins.

Values supplied when the document is consumed are kept: an uploaded title, ASN, created date or custom
field value, a mail rule's title, a barcode ASN, and values assigned by a consumption workflow. Targets fill the
remaining fields before "Document Added" workflows run, so those workflows can use or overwrite the values.

Which templates apply also depends on permissions:

- A template is only used if the document's owner can view it and the template's owner can edit the document. This means users'
  templates apply to their own documents, and sharing a template with another user only applies it to documents of theirs that
  the template's owner may edit.
- A template owned by a superuser applies to the documents of everyone it is shared with.
- Templates without an owner only apply to documents without an owner.
- Documents without an owner, for example from the consumption directory, consider every enabled template.

These are the owner and permissions set by the upload, the mail rule or a consumption workflow. Changes made later by a "Document
Added" workflow do not affect which templates ran.

Turn off **Enabled** to pause a template without deleting it. Disabled templates never run automatically, but
can still be run manually.

## Running templates manually

To run templates on documents that are already in Paperless-ngx, open the **Actions** menu on the document
details page:

- **Run Zone OCR** runs every enabled template that matches the document, that both you and the
  document's owner can view and whose owner can edit the document, the same templates that would run
  automatically.
- The button next to it opens a dialog where you can choose one template to run
  instead. A template you choose runs even if it does not match the document, is disabled, or the document's
  owner cannot view it.

Both actions use the file version selected in document details. The latest version is selected by default.
Extracted values update the document's metadata, which is shared across its versions. If no template
applies to the document, nothing is run. Otherwise the run is processed in the background and appears in the
task list. The document shows the extracted values once the task finishes.

The bulk editor's **Run Zone OCR** action opens the same dialog for the selected documents. Bulk runs use
the latest version of each document and are processed in the background.

!!! warning

    Running zone OCR manually or in bulk overwrites the fields it fills. A target that produces no value
    leaves its field unchanged.

Managing OCR templates requires the OCR template permissions. Running zone OCR on documents requires
permission to change them, and choosing a template requires permission to view it.
