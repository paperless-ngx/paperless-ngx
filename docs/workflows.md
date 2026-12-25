---
title: Workflows
---

# Workflows

Workflows are the most powerful way to automate Paperless-ngx. They can assign tags, correspondents, custom fields and permissions,
send emails, call other services, apply AI suggestions and more, either as documents come in, when they change or on a schedule.

Each workflow has one or more 'triggers' and 'actions'. Triggers are events (with optional filters) that will cause the workflow
to be run and actions are what is then applied.

Workflows and the actions they contain are applied sequentially by sort order. For "assignment" actions, subsequent
workflow actions will override previous assignments, except for assignments that accept multiple items e.g. tags, custom
fields and permissions, which will be merged.

## Examples

| To do this                                         | Trigger                                                        | Action                                                                                                              |
| -------------------------------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Give documents from someone's scan folder an owner | Consumption Started, filtered by file path                     | [Assignment](#workflow-action-assignment) of the owner and permissions                                              |
| Give all bills from a company a consistent title   | Document Added, filtered by correspondent and document type    | [Assignment](#workflow-action-assignment) of the title `{{ correspondent }} {{ created_year }}-{{ created_month }}` |
| Get a reminder 30 days before a contract ends      | Scheduled, using a date custom field and an offset of -30 days | [Email](#workflow-action-email)                                                                                     |
| Fill in missing details with AI                    | Document Added, filtered by an inbox tag                       | [Apply AI Suggestions](#workflow-action-apply-ai-suggestions) for correspondent, document type and tags             |
| Notify another service about new documents         | Document Added                                                 | [Webhook](#workflow-action-webhook)                                                                                 |

## Workflow Triggers

### Types {#workflow-trigger-types}

1. **Consumption Started**: _before_ a document is consumed, so triggers can only filter by source, file path, file name and mail rule
2. **Document Added**: _after_ a document is added. File path and source information is no longer available,
   but the document content and metadata such as document type, tags, etc. can now be used for filtering.
3. **Document Updated**: when a document is updated, with the same filters as 'added'.
4. **Scheduled**: runs workflows at a specific time, based on the document's added, created or updated date or a (date) custom field. You
   can also specify a day offset from the date (positive offsets will trigger after the date, negative offsets will trigger before)
   and whether the trigger is recurring.
5. **Manual**: only runs when you choose to, see [running a workflow manually](#running-a-workflow-manually).

```mermaid
flowchart TD
    consumption{"Matching
    'Consumption'
    trigger(s)"}

    added{"Matching
    'Added'
    trigger(s)"}

    updated{"Matching
    'Updated'
    trigger(s)"}

    scheduled{"Documents
    matching
    trigger(s)"}

    manual{"Matching
    'Manual'
    trigger(s)"}

    A[New Document] --> consumption
    consumption --> |Yes| C[Workflow Actions Run]
    consumption --> |No| D
    C --> D[Document Added]
    D -- Paperless-ngx 'matching' of tags, etc. --> added
    added --> |Yes| F[Workflow Actions Run]
    added --> |No| G
    F --> G[Document Finalized]
    H[Existing Document Changed] --> updated
    updated --> |Yes| J[Workflow Actions Run]
    updated --> |No| K
    J --> K[Document Saved]
    L[Scheduled Task Check<br/>hourly at :05] --> M[Get All Scheduled Triggers]
    M --> scheduled
    scheduled --> |Yes| N[Workflow Actions Run]
    scheduled --> |No| O[Document Saved]
    N --> O
    P[User Runs Workflow] --> manual
    manual --> |Yes| Q[Workflow Actions Run]
    manual --> |No| R[Document Saved]
    Q --> R
```

### Filters {#workflow-trigger-filters}

**Consumption Started** triggers can filter by:

- Source: consume folder, API, web UI or mail fetch.
- File name, including wildcards e.g. \*.pdf will apply to all pdfs.
- File path, including wildcards. With [`PAPERLESS_CONSUMER_RECURSIVE`](configuration.md#PAPERLESS_CONSUMER_RECURSIVE) enabled
  this allows, for example, assigning documents to different owners based on the upload directory.
- Mail rule. Choosing this option will force 'mail fetch' to be the workflow source.

All other triggers can filter by:

- File name.
- Content, using the same [matching algorithms](matching.md#matching) as tags etc.
- Tags: has any, all or none of the specified tags.
- Document type, correspondent and storage path: has a specific one, any of several or none of several.
- Custom fields, using the same queries as the document list filters.

### Running a workflow manually {#running-a-workflow-manually}

To run a workflow with a **Manual** trigger, choose **Run workflow** from the "Actions" menu, either for selected documents in the
document list or on an individual document.

You will be asked which workflow to run. From the document list, the workflow's trigger filters apply by default, so
documents that do not match are skipped. You can choose to **run on all selected documents** to ignore the filters.
From an individual document, filters are ignored by default.

Manual runs happen in the background and the document list is not refreshed automatically when
they finish, so you may need to reload it to see the results.

## Workflow Actions {#workflow-action-types}

### Assignment {#workflow-action-assignment}

"Assignment" actions can assign:

- Title, see [workflow placeholders](#workflow-placeholders) below
- Tags, correspondent, document type and storage path
- Document owner
- View and / or edit permissions to users or groups
- Custom fields, optionally with a value. If no value is set, the field is only added to the
  document and any value it may already have is left untouched. If a value is set, it will
  overwrite an existing value of that field on the document.

### Removal {#workflow-action-removal}

"Removal" actions can remove either all of or specific sets of the following:

- Tags, correspondents, document types or storage paths
- Document owner
- View and / or edit permissions
- Custom fields

### Email {#workflow-action-email}

"Email" actions can send documents via email. This action requires a mail server to be [configured](configuration.md#email-sending). You can specify:

- The recipient email address(es) separated by commas
- The subject and body of the email, which can include placeholders, see [placeholders](#workflow-placeholders) below
- Whether to include the document as an attachment

### Webhook {#workflow-action-webhook}

"Webhook" actions send a POST request to a specified URL. You can specify:

- The URL to send the request to
- The request body as text or as key-value pairs, which can include placeholders, see [placeholders](#workflow-placeholders) below.
- Encoding for the request body, either JSON or form data
- The request headers as key-value pairs

For security reasons, webhooks can be limited to specific ports and disallowed from connecting to local URLs. See the relevant
[configuration settings](configuration.md#workflow-webhooks) to change this behavior. If you are allowing non-admins to create workflows,
you may want to adjust these settings to prevent abuse.

### Move to Trash {#workflow-action-move-to-trash}

"Move to Trash" actions move the document to the trash. The document can be restored
from the trash until the trash is emptied (after the configured delay or manually).

"Move to Trash" is always executed at the end of the workflow run, regardless of its position in the action list, and no other
workflow will be executed on the document afterwards. With a **Consumption Started** trigger, consumption is aborted and the file is
deleted.

### Password Removal {#workflow-action-password-removal}

"Password Removal" actions attempt to remove password protection from encrypted PDF documents. You can specify:

- One or more passwords to try, one per line (commas within a password are supported)
- Each password is tried in order until one successfully unlocks the document

The original file is not modified. The decrypted file is added as a new [document version](usage.md#document-file-versions) and the
encrypted one is kept in the version history. Encrypted PDFs cannot be OCR'ed, so the encrypted version usually has no
extracted text.

With a **Consumption Started** trigger, the encrypted file is consumed first and the password is removed immediately afterwards, so
the document will briefly exist without text. With any other trigger the password is removed right away.

Passwords cannot be labeled, so to handle different types of PDFs with different passwords create separate workflows.

### Remote OCR {#workflow-action-remote-ocr}

"Remote OCR" actions send the document to the configured remote OCR engine instead of processing it
locally. To use remote OCR selectively, set the [remote OCR mode](configuration.md#PAPERLESS_REMOTE_OCR_MODE)
to `workflow_only` then add this action to a workflow that matches only the documents you
want sent to the remote engine. See [Remote OCR](advanced_usage.md#remote-ocr) for the engine setup. The action only works with
a **Consumption Started** trigger.

If the remote engine is not configured, or does not support the document's file type, the document is
processed locally instead and a warning is written to the log.

### Apply AI Suggestions {#workflow-action-apply-ai-suggestions}

"Apply AI Suggestions" actions ask the configured AI service for title and metadata suggestions,
the same as the AI suggestions shown on the document detail page, except applied automatically and in bulk.
It requires [AI features](ai.md) to be enabled. You can specify:

- Which suggestions to apply: title, tags, correspondent, document type, storage path and / or created
  date. Suggestions for fields you did not select are discarded.
- Whether to create missing items. By default only tags, correspondents and document types that
  already exist are assigned and any other suggestion is dropped. With this enabled, suggested items
  that do not exist are created. Storage paths are never created.
- Whether to overwrite existing values. By default a field is only filled in if it is currently empty.
  Note that documents almost always already have a title and created date, so if you select those you
  will usually want to enable this too. Tags are an exception: suggested tags are always added and
  never replace the document's existing tags.
- Additional instructions for this action. For example, "Include the invoice number in the title."
  Paperless asks the model to prioritize these instructions over conflicting
  [global instructions](configuration.md#PAPERLESS_AI_LLM_ADDITIONAL_INSTRUCTIONS).
  Enter plain text. Workflow placeholders are not expanded. These instructions apply only
  when the action runs and do not affect manual suggestions.

The action works with every trigger **except Consumption Started**, because suggestions are made from
the document's text. Documents without any text are skipped. The action runs in the background and the document is
updated once the suggestions come back.

!!! warning

    Every matching document results in a query to the AI service, which may incur costs and have privacy
    implications. Queries can be slow, so a workflow matching a large number of documents can occupy the
    task queue, and delay consumption of new documents, etc. Consider narrowing the trigger filters,
    running in small batches and / or increasing workers.

## Workflow placeholders

Titles, emails and webhook payloads can use [Jinja templates](https://jinja.palletsprojects.com/en/3.1.x/templates/),
including [logical structures](https://jinja.palletsprojects.com/en/3.1.x/templates/#list-of-control-structures)
and [filters](https://jinja.palletsprojects.com/en/3.1.x/templates/#id11). Dates can be [localized](file-names.md#date-localization),
for example:

```jinja2
{{ created | localize_date('MMMM', 'en_US') }}
<!-- Output: "January" -->
```

The following placeholders are available with any trigger type. Note that with **Consumption Started** triggers no automatic tags etc.
have been applied yet.

| Placeholder         | Value                                                                                                                                                                                       |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `correspondent`     | Correspondent name                                                                                                                                                                          |
| `document_type`     | Document type name                                                                                                                                                                          |
| `owner_username`    | Owner username                                                                                                                                                                              |
| `original_filename` | Original file name without extension                                                                                                                                                        |
| `filename`          | Current file name without extension. For "added" workflows this may not be final yet, you can use `{{ original_filename }}`                                                                 |
| `doc_title`         | Current document title (cannot be used in title assignment)                                                                                                                                 |
| `custom_fields`     | Custom field names mapped to their type and value, as in [file name templates](file-names.md#additional-variables). In title assignments, fields assigned by the same action are available. |
| `added`             | Added datetime                                                                                                                                                                              |

These are not available with **Consumption Started** triggers:

| Placeholder | Value                                                                                                    |
| ----------- | -------------------------------------------------------------------------------------------------------- |
| `created`   | Created date                                                                                             |
| `doc_url`   | URL to the document in the web UI. Requires [`PAPERLESS_URL`](configuration.md#PAPERLESS_URL) to be set. |
| `doc_id`    | Document ID                                                                                              |

For custom fields, use for example `{{ custom_fields.Invoice.value }}`, or `{{ custom_fields | get_cf_value("Invoice", "") }}` for a
fallback when the field is missing.

Parts of the `added` and `created` dates are available by adding `_year`, `_year_short`, `_month`, `_month_name`, `_month_name_short`, `_day` or
`_time`, e.g. `{{ created_year }}` or `{{ added_month_name }}`.

## Workflow permissions

All users who have application permissions for editing workflows can see the same set
of workflows. In other words, workflows themselves intentionally do not have an owner or permissions.

Given their potentially far-reaching capabilities, including changing the permissions of existing documents, you may want to restrict access to workflows.
