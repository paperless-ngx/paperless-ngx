---
title: OCR Templates
---

# OCR Templates {#ocr-templates}

OCR templates read text from fixed areas ("zones") of a document and write it to a
[custom field](usage.md#custom-fields), or to the document's title, archive serial number or created date. They are
useful for documents that always share the same layout, such as bills from a particular utility. They allow you
to draw a zone around the account number once, and every new bill gets its account number filled in.

Like tags or document types, each template has a [matching algorithm](advanced_usage.md#matching) that
decides which documents it automatically applies to (or not), based on their content.

## Creating a template

1. Open **OCR Templates** under "Manage" and choose **Add Template**.
2. Give the template a name and set up its matching, for example **Any word** with the utility's name. Choose
   **None** for a template that should only ever be run manually.
3. Search for a sample document with the layout the template is for. Its pages are shown next to the template
   settings.
4. Draw zones on the document. Click a zone to select and edit it.
5. Choose the field each zone fills.
6. Use **Test** to run OCR on the selected zone of the sample document and see the text it finds and the value
   that would be written.

Zones are positioned relative to the sample document's page, so templates work best when the documents they
match have an identical layout. Keep the matching specific enough that it only catches documents with that
layout. When more than one template applies to a document, the first one by name fills a field and later
templates do not overwrite it.

## Zone settings

- **Page**: the page the zone is on. Turn on **Last page** for zones that are always on the final page,
  regardless of how many pages a document has. If the number of pages cannot be determined, the zone is skipped.
- **OCR language**: the Tesseract languages used to read the zone. Languages other than the defaults must be
  installed, see [`PAPERLESS_OCR_LANGUAGES`](configuration.md#PAPERLESS_OCR_LANGUAGES).
- **Transform**: post-processing applied to the text, such as stripping whitespace, keeping only numbers,
  parsing a date or reading a QR code or barcode instead of text.
- **Date format**: for the "Parse date" transform, the format of the date using
  [Python date codes](https://docs.python.org/3/library/datetime.html#format-codes), e.g. `%d.%m.%Y`.
  Leave it empty to detect the format automatically. Numeric dates such as `08.06.2026` are then read in
  the order set by [`PAPERLESS_DATE_ORDER`](configuration.md#PAPERLESS_DATE_ORDER).
- **Validation regex**: a regular expression the whole value must match. Values that do not match are not
  written.

Zones can fill custom fields of type text, long text, URL, date, integer, number, monetary or boolean.
Document link and select fields are not supported.

## Combining zones

When several zones fill the same field, a **Combined value** setting appears for that field. Use it to arrange
the zones' values with `{Zone name}` tokens and any text in between, for example `{Start} - {End}`. If it
is left empty, the values are joined with spaces in zone order.

## When templates run

When a document is added, every enabled template that matches its content runs automatically, reading the
zones from the archived file, or from the original PDF or image when there is no archived file. A template is
only used if the document's owner can view it and the template's owner can edit the document. Users' templates
apply to their own documents, and a template shared with another user only applies to documents of theirs that
the template's owner may edit.
Superusers can edit every document, so a template owned by a superuser applies to the documents of everyone it
is shared with. Unowned templates only apply to documents without an owner. The owner and edit permissions
here are the ones set by the upload, the mail rule or a consumption workflow. A document without an owner at
that point, for example from the consume folder or a mail rule without an owner, considers every enabled
template. An owner or permissions assigned later by a "Document Added" workflow do not change which templates
ran. Templates run in name order, so if two templates fill the same field, the first one wins.

Zone OCR keeps values supplied when the document is consumed: an uploaded title, ASN, created date or custom
field value, a mail rule's title, a barcode ASN, and values assigned by a consumption workflow. Zones fill the
remaining fields before "Document Added" workflows run, so those workflows can use or overwrite the values.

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

    Running zone OCR manually or in bulk overwrites the fields it fills. A zone that finds no value leaves its
    field unchanged.

Managing OCR templates requires the OCR template permissions. Running zone OCR on documents requires
permission to change them, and choosing a template requires permission to view it.
