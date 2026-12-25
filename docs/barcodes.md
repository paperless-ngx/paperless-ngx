---
title: Barcodes & Scanning
description: Split scanned documents, assign archive serial numbers and add tags using barcodes, and combine double-sided scans from a single-sided scanner.
---

# Barcodes and Double-Sided Scanning

## Barcodes {#barcodes}

Paperless can use barcodes to split documents and to assign archive serial numbers and tags. Each of these is enabled separately, see
[configuration](configuration.md#barcodes).

Barcodes are supported for PDF documents and, [if enabled](configuration.md#PAPERLESS_CONSUMER_BARCODE_TIFF_SUPPORT), TIFF images. All common
types are detected, including QR codes, Data Matrix, Code 39, Code 128 and EAN. The type does not matter, only the contents of the barcode.

### Document Splitting {#document-splitting}

With [`PAPERLESS_CONSUMER_ENABLE_BARCODES`](configuration.md#PAPERLESS_CONSUMER_ENABLE_BARCODES), a page with a separator barcode starts a new document. The
separator page itself is discarded.

This is intended for dedicated separator sheets such as PATCH-T pages.

If [`PAPERLESS_CONSUMER_BARCODE_RETAIN_SPLIT_PAGES`](configuration.md#PAPERLESS_CONSUMER_BARCODE_RETAIN_SPLIT_PAGES)
is enabled, the separator page is kept as the **first** page of the new document instead.

### Archive Serial Number Assignment

With [`PAPERLESS_CONSUMER_ENABLE_ASN_BARCODE`](configuration.md#PAPERLESS_CONSUMER_ENABLE_ASN_BARCODE), barcodes such as `ASN00123` set the document's
archive serial number, allowing quick reference back to the [original paper document](usage.md#usage-recommended-workflow).

If document splitting is also enabled, each ASN barcode starts a new document. Unlike separator pages, the page with the ASN barcode is kept.

### Tag Assignment

With [`PAPERLESS_CONSUMER_ENABLE_TAG_BARCODE`](configuration.md#PAPERLESS_CONSUMER_ENABLE_TAG_BARCODE), barcodes such as `TAG:invoice` assign tags. Use
[`PAPERLESS_CONSUMER_TAG_BARCODE_MAPPING`](configuration.md#PAPERLESS_CONSUMER_TAG_BARCODE_MAPPING) to define which barcodes assign which tags.

#### Splitting on Tag Barcodes

With [`PAPERLESS_CONSUMER_TAG_BARCODE_SPLIT`](configuration.md#PAPERLESS_CONSUMER_TAG_BARCODE_SPLIT), each page with a tag barcode also starts a new
document and is kept. This also requires document splitting to be enabled. Only the tags on its own pages are assigned to each document. This is useful for batch scanning, to both separate and
categorize documents in a single operation.

**Example:** A 6-page scan with TAG:invoice on page 3 and TAG:receipt on page 5 will create
three documents: pages 1-2 (no tags), pages 3-4 (tagged "invoice"), and pages 5-6 (tagged "receipt").

### Barcode Contents {#barcode-contents}

By default, Paperless only uses barcodes for splitting, ASNs and tags. With
[`PAPERLESS_CONSUMER_STORE_BARCODE_VALUES`](configuration.md#PAPERLESS_CONSUMER_STORE_BARCODE_VALUES)
enabled, it stores the content of every barcode with the document, e.g. payment codes or QR codes.

- Barcodes are listed on the **Metadata** tab with page, type and content, and can be copied.
- The API returns them in the `barcodes` field of `/api/documents/{id}/metadata/`.
- They can be [searched](searching.md#searching-barcodes), e.g. `barcodes:DE89370400440532013000`.
- Only the first [`PAPERLESS_CONSUMER_BARCODE_MAX_PAGES`](configuration.md#PAPERLESS_CONSUMER_BARCODE_MAX_PAGES)
  pages are scanned. Reprocessing reads the barcodes of existing documents.
- Each version keeps its own barcodes, and the newest version's are shown and searched.

## Double-sided documents {#collate}

If your scanner has an automatic document feeder (ADF) that only scans a single side, paperless can combine two separate scans into one document with
the pages in the correct order. This feature is turned off by default, see [configuration](configuration.md#collate) on how to turn it on.

### Usage example {#usage-example}

Suppose you have a double-sided document with 6 pages (3 sheets of paper):

1.  Put the stack into your ADF as normal, which will scan pages 1, 3, and 5. Upload the scan into the `double-sided` sub-directory of the
    consumption directory. You need to create this directory yourself.
2.  Turn your stack upside down (without reordering the sheets of paper) and scan it again, which will scan pages 6, 4, and 2. Upload this
    scan into the same directory.

Paperless then combines both scans, and the resulting document will have the pages 1-6 in the correct order.

!!! tip

    When scanning the even numbered pages, you can omit the last empty pages, if there are
    any. For example, if page 6 is empty, you only need to scan pages 2 and 4. _Do not_ omit
    empty pages in the middle of the document.

### Things that could go wrong

- If the second scan has more pages than the first (e.g. the ADF skipped a few pages), paperless will discard both and give you an error message.
  Start again with the odd pages.
- The scans need to be consumed in the correct order, and one at a time. Make sure that paperless is running while you upload the files. If you're using
  polling, set [`PAPERLESS_CONSUMER_POLLING_INTERVAL`](configuration.md#PAPERLESS_CONSUMER_POLLING_INTERVAL) to a value lower than it takes for the
  second scan to appear, like 5-10 or even lower.
- The second scan must be uploaded within 30 minutes. After that, the next scan is considered the first one of a new document.

### Interaction with "subdirs as tags"

The collation feature can be used together with the [subdirs as tags](configuration.md#consume_config)
feature (but this is not a requirement). Just create a correctly named double-sided subdir
in the hierarchy and upload your scans there. For example, both `double-sided/foo/bar` as
well as `foo/bar/double-sided` will cause the collated document to be treated as if it
were uploaded into `foo/bar` and receive both `foo` and `bar` tags, but not `double-sided`.

### Interaction with document splitting

You can use the [document splitting](#document-splitting) feature, but if you use a normal
single-sided split marker page, the split document(s) will have an empty page at the front (or
whatever else was on the backside of the split marker page.) You can work around that by having
a split marker page that has the split barcode on _both_ sides. This way, the extra page will
get automatically removed.
