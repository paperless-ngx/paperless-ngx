---
title: Usage
---

# Usage

Paperless-ngx is an application that manages your personal documents. With
the (optional) help of a document scanner (see [the scanners wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Scanner-&-Software-Recommendations)), Paperless-ngx transforms your unwieldy
physical documents into a searchable archive and provides many utilities
for finding and managing your documents.

## Getting started

1.  [Add some documents](#adding-documents-to-paperless-ngx), by dragging them into the web UI or
    using the consumption directory or [email](email.md).
2.  Create an inbox tag, which gets assigned to all new documents so you can see what still needs
    your attention.
3.  Go through your inbox and assign [tags, correspondents and document types](#terms-and-definitions).
    Paperless [learns from these](#suggestions-and-automatic-matching) and will start to assign or suggest them for you.
4.  Create [saved views](#saved-views) for the documents you regularly access.

New users can also take a tour of the web UI from the dashboard or the settings page. If you also need to
keep the paper, see [keeping paper originals](#usage-recommended-workflow).

## Adding documents to Paperless-ngx

When adding documents to paperless, it will perform the following operations on
your documents:

1.  OCR the document, if it has no text. Digital documents usually have
    text, and this step will be skipped for those documents.
2.  Create an archivable PDF/A document from your document, if needed. This can be
    changed with [`PAPERLESS_ARCHIVE_FILE_GENERATION`](configuration.md#PAPERLESS_ARCHIVE_FILE_GENERATION).
3.  Perform automatic matching of tags, correspondents and types on the
    document before storing it in the database.

Paperless will always store the original document alongside any archived version.

### The consumption directory

The primary method of getting documents into Paperless-ngx is by putting
them in the consumption directory, for example by having your scanner save files there.
When the consumer finds a new file, it is processed and stored in the media directory.

!!! warning

    Files are removed from the consumption directory once they have been consumed,
    so you should think of this folder as a temporary location.

### Web UI Upload

Use the upload button or simply drag a file anywhere into the app.

### Mobile upload {#usage-mobile_upload}

Please see [the wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects) for a user-maintained list of related projects and
software (e.g. for mobile devices) that is compatible with Paperless-ngx.

### Incoming Email

Paperless-ngx can consume documents from your email accounts, see [Incoming Email](email.md).

### REST API

You can also submit a document using the REST API, see [POSTing documents](api.md#file-uploads)
for details.

### Supported file types

- PDF documents and PNG, JPEG, TIFF, GIF, BMP, WebP and HEIC images are processed with OCR.
- Plain text and CSV files are added as they are.
- With the optional [Tika integration](configuration.md#tika), Paperless also supports Office documents (.docx, .doc, .odt, .rtf, .ppt,
  .pptx, .odp, .xls, .xlsx, .ods) and emails (.eml).

### Duplicate documents

By default, Paperless-ngx **does not reject duplicates**. If you consume a file whose
contents match an existing document (same original or archive checksum), the new copy is
still consumed and a warning is logged.

When a document has duplicates, a **Duplicates** tab appears on its detail page, listing
the other documents you can view that share the same content (including any in the trash).
To find all documents with duplicates, choose **Duplicates** in the document list's text
filter dropdown, or use `has_duplicates=true` in the REST API.

If you would rather reject duplicates at consumption time (the pre-v3 behavior), set
[`PAPERLESS_CONSUMER_DELETE_DUPLICATES`](configuration.md#PAPERLESS_CONSUMER_DELETE_DUPLICATES)
to `true`. The duplicate file is then deleted instead of consumed, and the task fails with
a "Document already exists" message linking to the existing document.

## Organizing documents

### Terms and definitions

Each document has data fields that you can assign to them:

- A _Document_ is a piece of paper that sometimes contains valuable
  information.
- The _correspondent_ of a document is the person, institution or
  company that a document either originates from, or is sent to.
- A _tag_ is a label that you can assign to documents. Think of tags
  as more powerful folders: a single document can have multiple tags.
- A _document type_ is what a document is, such as a letter, bank
  statement, invoice or contract.
- The document _storage path_ is the location where the document files
  are stored. See [Storage Paths](file-names.md#storage-paths) for
  more information.
- The _date added_ of a document is the date the document was scanned
  into paperless. This cannot be changed.
- The _date created_ of a document is the date the document was
  initially issued. This can be the date you bought a product, the
  date you signed a contract, or the date a letter was sent to you.
- The _archive serial number_ (short: ASN) of a document is the
  identifier of the document in your physical document binders. See
  [keeping paper originals](#usage-recommended-workflow) below.
- The _content_ of a document is the text that was OCR'ed from the
  document. This text is fed into the search engine and is used for
  matching tags, correspondents and document types.
- Paperless-ngx also supports _custom fields_ which can be used to
  store additional metadata about a document.

### Using tags and document types {#basic-searching}

Document types allow you to classify documents according to what they
are, such as "Receipt", "Invoice", or "Contract". Not all documents need
one. As long as the types you define help you organize your collection in
the way you want, paperless is doing its job.

Tags can be used in many different ways. If you have a binder for documents
related to university, your car or health care, you can create these binders in
paperless by creating tags. Unlike a physical document, which cannot magically
appear in two different folders, a single document can have multiple tags.

!!! tip

    Imagine you're working on a particular task, such as signing up for
    university. You can tag all the documents that are relevant to this task
    without destroying the already existing organization. When you're done, delete
    the tag again. Or keep it, up to you.

Here are a couple examples of tags and types that you could use in your
collection.

- An `inbox` tag for newly added documents that you haven't manually
  edited yet.
- A tag `car` for everything car related (repairs, registration,
  insurance, etc)
- A tag `todo` for documents that you still need to do something with,
  such as reply, or perform some task online.
- A tag `bank account x` for all bank statement related to that
  account.
- A tag `mail` for anything that you added to paperless via its mail
  processing capabilities.
- A tag `missing_metadata` when you still need to add some metadata to
  a document, but can't or don't want to do this right now.

### Nested Tags

Tags can have a 'parent' tag, creating a hierarchy with a maximum depth of 5. When
a tag is added to a document, all of its parent tags are also added automatically
and similarly, when a tag is removed from a document, all of its child tags are
also removed. Additionally, assigning a parent to an existing tag will automatically
update all documents that have this tag assigned, adding the parent tag as well.

### Suggestions and automatic matching

Paperless can assign tags, correspondents, document types and storage paths automatically, using rules or by learning from your existing
documents, see [matching](matching.md#matching). To do more when documents are added or updated, use [workflows](workflows.md).

Paperless-ngx can suggest tags, correspondents, document types and storage paths for documents based on the content of the document. This is done using a (non-LLM) machine learning model that is trained on the documents in your database. The suggestions are shown in the document detail page and can be accepted or rejected by the user.

Suggestions are requested automatically when you open a document that still has an inbox tag. To only request them by pressing the "Suggest" button instead, turn off "Automatically request suggestions for inbox documents" under Settings > Documents.

Paperless-ngx can also use a large language model (LLM) for suggestions and to chat with your documents. This is optional and disabled by default, see [AI features](ai.md).

### Custom Fields {#custom-fields}

Custom fields let you attach data to documents which does not fit in the existing set of fields.

1. First, create a custom field (under "Manage"), with a given name and data type. This could be something like "Invoice Number" or "Date Paid", with a data type of "Number", "Date", "String", etc.
2. Add the field to a document using the "Custom Fields" menu on the document detail page, then enter a value.
3. Fields can be removed by hovering over the field name revealing a "Remove" button.

An optional **Description** appears below the field on the document detail page. For example,
a description can explain whether an amount includes tax.

With AI enabled, select **Enable AI suggestions** on a text, date, integer, number or monetary
field to include its name, type and description in document suggestion requests. This is off
by default. Only include information you are comfortable sending to your AI provider.
For monetary fields, the request also includes the field's default currency so that a
receipt with an ambiguous currency symbol can use that currency.

For users who can view custom fields, the document's `ai_suggestions` API response can include
`custom_fields` keyed by field ID. Each suggestion includes a value and a quote from the document.
The classification request considers empty fields and fields not yet attached to the document.
It skips custom fields if their definitions leave too little room for the document.
Each enabled field uses some of the AI model's context, so enable only the fields you need or increase
[`PAPERLESS_AI_LLM_CONTEXT_SIZE`](configuration.md#PAPERLESS_AI_LLM_CONTEXT_SIZE) if you use many.
On the document detail page, use **Suggest** with AI enabled. Hover over a suggested value
below an empty field to review the source quote. Select the value to fill the field, then
review your changes before saving.
For fields that aren't on the document yet, select the field name and value under
**Suggestions** below the custom fields menu to add both in one step.

As with other changes on the document detail page, added or removed fields are not saved until you hit the "Save" button. The same field cannot be added to a document more than once.

!!! note

    Once the data type for a field is set, it cannot be changed.

The following custom field types are supported:

- `Text`: any text, up to 128 characters
- `Long Text`: any text
- `Boolean`: true / false (check / unchecked) field
- `Date`: date
- `URL`: a valid url
- `Integer`: integer number e.g. 12
- `Number`: float number e.g. 12.3456
- `Monetary`: [ISO 4217 currency code](https://en.wikipedia.org/wiki/ISO_4217#List_of_ISO_4217_currency_codes) and a number with exactly two decimals, e.g. USD12.30
- `Document Link`: reference(s) to other document(s) displayed as links, automatically creates a symmetrical link in reverse
- `Select`: a pre-defined list of strings from which the user can choose

## Finding documents

You can filter the document list by tags, correspondents, document types, and other criteria, or use the
[search](searching.md), which also covers the content of your documents.

### Saved views

When you've started organizing your documents, create a couple saved
views for document collections you regularly access. These are like labeled
binders on your desk, except that they update themselves as you add documents. Saved views can
be shown on the dashboard, in the sidebar or both.

## Working with documents

Select documents in the document list to edit them in bulk, or open a document to view and edit its details.

### Editing PDFs {#pdf-actions}

Paperless-ngx supports basic editing operations for PDFs, either from the 'PDF Editor' on a document's detail page or by selecting
multiple documents for 'bulk editing':

- Merging documents: bulk editing.
- Rotating documents: bulk editing or the PDF editor.
- Splitting documents, deleting pages and re-arranging pages: the PDF editor.

Edits are saved as a new [version](#document-file-versions) or as new documents, so the original file is not altered.

### Document File Versions

Think of versions as **file history** for a document.

- Versions track the underlying file and extracted text content (OCR/text).
- Metadata such as tags, correspondent, document type, storage path and custom fields stay on the "root" document.
- Version files follow normal filename formatting (including storage paths) and add a `_vN` suffix (for example `_v1`, `_v2`).
- By default, search and document content use the latest version.
- In document detail, selecting a version switches the preview, file metadata and content (and download etc buttons) to that version.
- Deleting a non-root version keeps metadata and falls back to the latest remaining version.
- From the document list, select two or more documents and choose **Merge as versions** to combine them under one entry. Select the root document whose metadata and permissions should be retained; the other selected documents become file versions. The root may already have versions, but documents being added as versions must not have version histories of their own.
- From a document's **Versions** menu, choose **Existing** to search for another document and add it as a version of the current document.
- Documents merged as versions give up their archive serial number. If the root has no ASN of its own it takes the first one, otherwise the ASNs are released and the removal is logged.
- Merging as versions cannot be undone from the UI, and deleting the root document moves its versions to the trash as well.

### Document History

Paperless-ngx records all changes to a document, which are visible under the "History" tab. Changes made by workflows record the 'actor'
as "System". This can be disabled with [`PAPERLESS_AUDIT_LOG_ENABLED`](configuration.md#PAPERLESS_AUDIT_LOG_ENABLED).

### Document Trash

When you delete a document it is moved to the trash, where it can be restored until the trash is emptied. Documents are automatically removed from the trash
after 30 days by default, see [`PAPERLESS_EMPTY_TRASH_DELAY`](configuration.md#PAPERLESS_EMPTY_TRASH_DELAY).

Additionally you may configure a directory where deleted files are moved to when the trash is emptied with [`PAPERLESS_EMPTY_TRASH_DIR`](configuration.md#PAPERLESS_EMPTY_TRASH_DIR).
Only the original file is kept, the archive file and all database information is permanently removed.

## Sharing documents from Paperless-ngx

Paperless-ngx supports sharing documents with other users by assigning them [permissions](permissions.md#object-permissions)
to the document. Document files can also be shared externally via [share links](#share-links), [email](#email-sharing)
or using [email](workflows.md#workflow-action-email) or [webhook](workflows.md#workflow-action-webhook) actions in workflows.

### Share Links

"Share links" are public links to files (or an archive of files) and can be created and managed under the 'Send' button on the document detail screen or from the bulk editor.

- Share links do not require a user to login and thus link directly to a file or bundled download.
- Links are unique and are of the form `{paperless-url}/share/{randomly-generated-slug}`.
- Links can optionally have an expiration time set.
- After a link expires or is deleted users will be redirected to the regular paperless-ngx login.
- From the document detail screen you can create a share link for that single document.
- From the bulk editor you can create a **share link bundle** for any selection. Paperless-ngx prepares a ZIP archive in the background and exposes a single share link. You can revisit the "Manage share link bundles" dialog to monitor progress, retry failed bundles, or delete links.
- A prepared bundle ZIP remains available through its share link until the link expires or is deleted. Changing document permissions or deleting a source document does not remove files already included in that ZIP.

!!! tip

    If your paperless-ngx instance is behind a reverse-proxy you may want to create an exception to bypass any authentication layers that are part of your setup in order to make links truly publicly-accessible. Of course, do so with caution.

### Email Sharing {#email-sharing}

Paperless-ngx supports directly sending documents via email. If an email server has been [configured](configuration.md#email-sending)
the "Send" button on the document detail page will include an "Email" option. You can also share files via email automatically by using
a [workflow action](workflows.md#workflow-action-email).

## Keeping paper originals {#usage-recommended-workflow}

Some documents, such as contracts and certificates, need to be kept in physical form. The archive serial number (ASN)
lets you find the original without having to organize your paper documents by topic:

1.  Before scanning, write a running number on the document, starting at one and counting upwards. This is the ASN.
2.  Scan the document, and assign the ASN to it in paperless.
3.  Store the original in a binder, sorted by ASN. When the binder is full, label it with the range of ASNs
    (e.g. "Documents 1 to 343") and start a new one.

When you need the original, search for the document in paperless and use its ASN to find it in your binders.

!!! tip

    Instead of writing the number by hand, you can use barcode labels formatted like `ASN00001` and have
    paperless [assign the ASN automatically](barcodes.md#barcodes).

## Keyboard shortcuts / hotkeys

A list of available hotkeys can be shown on any page using <kbd>Shift</kbd> +
<kbd>?</kbd> or "Shortcuts" in the user menu. The help dialog shows only the keys that are currently available
based on which area of Paperless-ngx you are using.
