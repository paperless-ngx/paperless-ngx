# NFC Normalization: Design

**Date:** 2026-11-04
**Branch base:** `dev`
**Status:** Draft, revised after a data-loss review. Pending approval.
**Motivating report:** discussion #14689 (a document is reported as missing and
orphaned at the same time; the name contains `ü`).

## Problem

A string such as `für` can be stored precomposed (NFC, `ü` = U+00FC) or
decomposed (NFD, `u` + U+0308). The two render identically and compare unequal.
Paperless-ngx compares names in many places, and any pair that disagrees on form
produces a silent failure: a file reported as both missing and orphaned, a
duplicate tag or correspondent, a mail or workflow filter that never matches.

NFC normalization already exists, but only as scattered call sites:

- `FilePathTemplate.render` normalizes the final rendered path
  (`templating/filepath.py`), so every generated `filename` and
  `archive_filename` is NFC.
- Mail attachment names and titles are normalized at consume time
  (`paperless_mail/mail.py`).
- Uploaded file names are normalized in `views.py`.
- The classifier normalizes document content (`classifier.py`).

That is correct only while every writer and every comparison happens to go
through one of those sites. Three kinds of gap remain.

1. **Legacy data.** Nothing normalized rows or files written before the path fix,
   and nothing repairs a document whose DB name and disk name disagree.
2. **Unnormalized stored text.** Anything that reaches a model field without
   passing a normalizing call site (API payloads for names and titles, the mail
   correspondent name) is stored as given. Unique constraints and exact lookups
   then treat NFC and NFD as different values.
3. **Unnormalized comparisons against external input.** Several matchers compare
   a stored pattern against text that arrives from outside (attachment names,
   file names on disk, OCR content) with no normalization on either side. A
   field-level guard cannot fix these, because the external side is never stored.

## Goals

- Everything stored that is used as a name, title, path or match key is NFC.
- Every comparison of such a value against external input is
  normalization-insensitive.
- The invariant cannot silently regress when a new writer or field is added.
- Existing installs can be repaired, with the DB and disk kept consistent, and
  without any risk of losing or orphaning a document.

## Non-goals

- `Document.content` and `notes`. They are not match keys on the storing side,
  search already normalizes them, and backfilling OCR text is large.
- Mail rule `filter_from`, `filter_to`, `filter_subject` and `filter_body`. They
  are sent to the IMAP server as SEARCH criteria and matched by the server, not
  by us (`make_criterias`, `paperless_mail/mail.py`). How a server treats NFC
  against NFD is server specific, so rewriting the user's string could break a
  rule that works today. They are left as typed.
- `WorkflowAction.assign_title`, which is a Jinja template.
- Making a filesystem keep the names we write. Storage that rewrites names
  (ZFS with `normalization=formD`, SMB, macOS hosts) is handled by the
  comparison fix and the sanity checker, not prevented.
- Backfilling `original_filename` (see Decisions).
- Backfilling unique columns outside the merge list (`Workflow.name`,
  `MailAccount.name`, `MailRule` name). They are normalized on new writes only.

## Delivery in two phases

The review found that a single migration doing renames and merges is the
dangerous part of this change. A disk rename cannot be rolled back with a
transaction, and a merge deletes rows. So the work is split.

- **Phase 1** adds the invariant going forward and fixes the comparisons. It
  contains no data rewrite.
- **Phase 2** adds an opt-in repair command for existing installs, and then
  extends the field types to the filename columns.

Phase 1 is independently valuable and safe to ship alone. It tolerates legacy
rows: it only changes what is written and compared, and reading a legacy NFD row
returns exactly what is stored, so `source_path` still matches the NFD file on
disk.

## Phase 1: invariant and comparisons

### 1.1 NFC field types

Add `NFCCharField` and `NFCTextField`. Each overrides `get_prep_value` to apply
`unicodedata.normalize("NFC", value)` to string values and passes `None`
through. Each also overrides `pre_save` to set the normalized value back on the
instance, so the in-memory object and the DB never diverge (otherwise
`Tag.objects.create(name=nfd)` leaves `obj.name` NFD while the row holds NFC).
Normalization runs after `super().get_prep_value()` so non-`str` input is
handled first.

`get_prep_value` runs for `save()`, `create()`, `update()` and `bulk_*`, so every
writer is covered: the API, the consumer, workflows, mail, the importer, admin
and plugins. It also runs for exact lookup values, so `get_or_create(name=nfd)`
finds the NFC row, and unique constraints behave as if NFC and NFD were the same
value.

Fields to convert in phase 1:

- `Document`: `title`, `original_filename` (new writes only; passes `None`).
- `Tag`, `Correspondent`, `DocumentType`: `name` and `match`.
- `StoragePath`: `name`, `path` and `match`.
- `CustomField`: `name`. Custom field string values.
- `MailRule`: `filter_attachment_filename_include` and `_exclude`.
- `WorkflowTrigger`: `filter_filename`, `filter_path`.
- `Workflow.name`, `MailAccount.name`, `MailRule` name: new writes only.
- Any other name, title, path or match field found by the guard test.

`Document.filename` and `archive_filename` are deliberately **not** converted in
phase 1. Every generated value is already NFC. Converting the columns while
legacy NFD rows exist is hazardous: any code path that writes back a stored
value, such as the rollback paths in `file_moves.py` that restore
`old_filename`, would turn an NFD name into NFC while the file on disk is still
NFD. They convert in phase 2, after the repair exists.

These columns are `FilePathField`, not `CharField`, so phase 2 needs an
`NFCFilePathField` variant as well.

Length: NFC can lengthen a few strings (for example U+0344). The serializers
validate `max_length` against the normalized value, so an overflow is a
validation error, not a database error.

JSON fields cannot be covered by a field class. Custom field select option
labels (`extra_data["select_options"]`) are normalized explicitly in the
serializer.

The new field classes are a state-only change at the database level. The
implementation plan must confirm the generated SQL on SQLite, PostgreSQL and
MariaDB. In particular SQLite rebuilds a table when `AlterField` changes a
field's deconstructed class, and `Document` has a `GeneratedField`.

### 1.2 Pattern lookups are not covered by the field type

`get_prep_value` does not canonicalize every lookup. The `i*` lookups
(`icontains`, `istartswith`, `iendswith`, `iexact`) and the regex lookups build
their patterns outside it, and the repo filters on exactly these
(`filters.py` `CHAR_KWARGS`). The scheduled-workflow path also runs
`original_filename__iregex` in SQL against a column that is not backfilled
(`matching.py`).

So:

- The filter classes normalize search terms explicitly before building the
  lookup.
- Lookups against `original_filename` and any other column that may hold either
  form match both forms: the filter becomes `Q(<pattern NFC>) | Q(<pattern NFD>)`.
- A test covers each lookup type with NFC and NFD on each side.

### 1.3 Guard test

A test iterates the models of the project-owned apps (`documents`, `paperless`,
`paperless_mail`, `paperless_ai`) and asserts that every string-storage field
(`CharField`, `TextField`, `FilePathField` and subclasses) is an NFC type or is
named in an explicit allowlist with a reason. Third-party apps (auth, guardian,
auditlog, celery) are excluded. Adding a text field without making the choice
fails CI. This is what turns "no gaps today" into "no gaps later".

The initial allowlist, each with its reason: `Document.content`, `Note`
content, the IMAP filters, `assign_title`, `filename` and `archive_filename`
(until phase 2), and identifiers such as checksums and tokens.

### 1.4 Normalize at the comparison for external input

Fields cover what we store. These sites compare stored patterns against
external text and need normalization at the comparison itself, on the external
side (the stored side is already NFC):

| Site                                                                                | External text                                               | Current behavior                                                                     |
| ----------------------------------------------------------------------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `MailManager.filename_inclusion_matches` / `filename_exclusion_matches` (`mail.py`) | `att.filename`, passed raw from `_process_attachments`      | `lower()` only; NFD attachment name from a macOS sender never matches an NFC pattern |
| Workflow `filter_filename` (`matching.py`, consume and scheduled paths)             | `document.original_file.name`, `document.original_filename` | `lower()` only                                                                       |
| Workflow `filter_path` (`matching.py`)                                              | consume path from disk                                      | no normalization                                                                     |
| `matches()` (`matching.py`)                                                         | `document.get_effective_content()`                          | no normalization, while the classifier normalizes the same content                   |
| Mail correspondent name (`_correspondent_from_name`)                                | sender display name                                         | stored raw; fixed by the field type, listed for completeness                         |

For `matches()`, normalize the content and the match string the same way for
every algorithm, including the regex and fuzzy paths. A regex `match` that
depends on a decomposed sequence (for example a character class containing a
base letter plus a combining mark) changes meaning under NFC. The repair command
logs any `MATCH_REGEX` value that its normalization changes.

### 1.5 Sanity checker

Compare NFC-normalized forms when checking that a document's files exist and
when deciding which files in the media dir are orphaned. When a file is found
only under a different normalization form, report that distinctly (a name that
differs only by Unicode normalization) instead of missing plus orphaned. This
covers storage that rewrites names, which no field type can prevent. It also
gives the discussion #14689 user a message that names the cause.

## Phase 2: repair command

An opt-in management command, **not a migration**. The reasons are all about
files and deletes:

- A `RunPython` migration is one transaction on PostgreSQL and SQLite. A late
  failure rolls back every DB change while every disk rename persists, leaving
  the DB on NFD names and the disk on NFC names, which is the original bug.
- MariaDB cannot roll back DDL, so a mid-run crash leaves a partial state.
- A migration cannot offer a dry run, a resume, or an operator decision.

The command defaults to a dry run and applies with an explicit flag. The release
notes recommend running it, then taking a fresh export. A fresh install, or an
install with no NFD data, has nothing to do.

### 2.1 Order of operations

All pure-database work runs first, and disk renames run last, so a constraint
failure can never occur after a file has moved.

1. **Plan.** Compute every change in Python, grouping by the NFC form, never by
   database equality. (MariaDB's `utf8mb4_unicode_ci` collation is accent
   insensitive, so the database already considers some of these values equal and
   its equality cannot be trusted for grouping.) Pre-check unique collisions,
   length overflow and merge hazards. If any pre-check fails for an item, that
   item is skipped and reported. Nothing is changed during planning.
2. **Text and merges.** Normalize text fields and merge duplicates, one
   transaction per merge group.
3. **Files.** Rename files and update filename columns, one document at a time.

The dry run reports the database-side plan only. It cannot predict disk
collisions, permission failures or same-file behavior on the target filesystem,
and the output says so.

### 2.2 Merging duplicate named rows

The merge group is the actual unique criterion, taken from the model constraints:

- `Tag`, `Correspondent`, `DocumentType`, `StoragePath` (`MatchingModel`):
  normalized `name` plus `owner`, with `owner IS NULL` as its own group
  (`unique_name_owner` and the null-owner `name_uniq` constraint). Rows with
  different owners are never merged, including an owned row against an unowned
  one, since they never conflicted.
- `CustomField`: normalized `name` alone (`unique_name`, no owner).

Within a group the row with the lowest id survives. Merges follow these rules.

**Relations.** The set of relations to reassign is derived, not hand written: it
is every relation returned by `_meta.get_fields(include_hidden=True)`. Many
relations use `related_name="+"` (every `WorkflowAction.assign_*`,
`remove_*` and `assign_custom_fields`) and are invisible to
`_meta.related_objects`. Before deleting a row the command asserts that no
related rows remain, counting hidden relations, and aborts that group if any do.
The default `on_delete` behavior is never relied on, because on these models it
silently nulls or cascades. A test fails when a new relation to a merged model
is not covered.

Many-to-many and through-table reassignment uses add-ignoring-conflicts, then
clears the discarded rows, so a document that carries both the survivor and the
duplicate does not violate the through table's unique constraint.

Relations include trashed documents and document versions. Use the manager that
includes soft-deleted rows deliberately, and test it.

**Ids stored outside real foreign keys.** These are remapped from the discarded
id to the survivor id, because a delete leaves them dangling:

- `WorkflowAction.assign_custom_fields_values` (keyed by custom field id).
- `WorkflowTrigger.filter_custom_field_query` (JSON referencing fields).
- `SavedViewFilterRule.value` for the rule types that hold ids, including the
  JSON custom fields query rule.
- `SavedView.display_fields` (`custom_field_<id>` entries) and `sort_field`.
  The existing `post_delete` cleanup for `CustomField` only strips these and does
  not run for historical-model writes, so the command remaps them itself.
- `UiSettings.settings`, if inspection during planning shows it holds ids.

**Object permissions.** Guardian grants (`UserObjectPermission` and
`GroupObjectPermission`) are keyed by `object_pk` with no foreign key, so deleting
the discarded row orphans them and a user who could see the discarded row loses
it. The survivor receives the union of the grants.

**Tags.** `Tag.tn_parent` is `on_delete=CASCADE`, so deleting a tag deletes its
subtree and their through rows. Therefore:

1. Re-parent the discarded tag's children first.
2. Never merge a tag into its own ancestor or descendant. That pair is skipped,
   renamed with a suffix and logged, which also avoids a self-parent cycle.
3. Delete only after the children are verified to have moved.
4. Rebuild the tree caches afterward, since migration-style writes bypass
   treenode's own maintenance.
5. `is_inbox_tag` is OR-ed onto the survivor, otherwise newly consumed documents
   stop receiving an inbox tag. The nesting depth limit is re-checked.

**Matching settings.** When merged rows differ in `match`, `matching_algorithm`
or `is_insensitive`, the survivor's values win and the discarded values are
logged.

**Custom fields.** Merging loses data unless it is done carefully, so the rules
are strict.

- Merge only when `data_type` matches. `data_type` is not editable, and two
  same-named fields of different types store values in different columns. When
  they differ, rename the discarded field with a suffix and log it.
- For select fields, merge only when the option labels are identical, then remap
  `value_select` option ids. Otherwise treat it like a type mismatch.
- When a document has an instance of both fields, `(document, field)` is unique,
  so keep the survivor's value if it is non-null and otherwise the discarded
  value, and log the dropped value. Include soft-deleted instances, because the
  constraint applies to them too.
- Refuse to delete a field that still has instances.

### 2.3 Renaming files

The command renames only the NFC difference of the stored name. It does not
regenerate names from the storage path template, which could change names for
unrelated reasons. It reuses the file mover's primitives and checks from
`file_moves.py`.

Per document, in order:

1. Skip any row whose name is already NFC. Never move an already-NFC row.
2. Detect the same file first. On a normalization-insensitive filesystem the old
   and new names resolve to the same file, so compare `st_dev` and `st_ino` (or
   `os.path.samefile`) before any collision check. If they are the same file,
   update the database only. Without this, the mover's existence check
   (`file_moves.py` target-exists validation, and `generate_unique_filename`)
   treats the file as colliding with itself and would rename it to `_01`.
3. Probe the disk and the database for a free name when a target is taken,
   including names held by orphan files, as `generate_unique_filename` does.
   The suffix is applied to the document being changed, never to an existing row.
4. Rename on disk, then update the database row in its own short transaction,
   committed immediately. Original and archive are handled together.
5. Reconcile on re-run: if the old file is missing, the new file exists and the
   checksum matches, update the database only. This is the adoption pattern the
   mover already uses, and it makes the command safe to re-run after a crash.
6. Remove emptied directories using the existing helper.

A document whose file is missing or unreachable keeps `filename` and
`archive_filename` unchanged. The command skips and reports it. If the media
root is unreadable, or more than a configurable fraction of documents look
missing (a temporarily unmounted volume looks like exactly this), the file phase
aborts before changing anything. `PermissionError` and over-length names are
reported per document and never abort the run midway through a rename.

All rows are processed, including trashed documents and document versions.
Trashed documents keep their files, so skipping them leaves orphans when the
trash is emptied. Versions are separate rows with their own filenames.

### 2.4 After the run

Writes that bypass signals leave derived state stale, so the command:

- Clears the document caches for affected documents.
- Reports that the search index needs a reindex, and the classifier a retrain,
  since the classifier stores ids that no longer exist after a merge. These are
  run or clearly instructed, not assumed.
- Writes a log of every rename, merge, remap and skip.

### 2.5 Then convert the filename columns

Once the repair exists, convert `filename` and `archive_filename` to
`NFCFilePathField`. Until a given install has run the repair, a legacy NFD row
still reads back exactly as stored, and the generator still writes NFC, so the
mover repairs such a row lazily on its next move.

### 2.6 Importer

The importer loads a manifest through `loaddata`, which goes through the field
types. An old export that contains both an NFC and an NFD tag, correspondent or
custom field now violates the unique constraint on import. The importer fails
with a clear message naming the conflicting values and pointing at the repair
command. Merging inside the importer is a possible later change.

## Testing

- Field types: round trip, `update()`, `bulk_create`, `bulk_update`, `None`
  passthrough, in-memory instance normalized after save, and a lookup with the
  opposite form.
- One test per lookup type in 1.2, with NFC and NFD on each side.
- Guard test as described.
- One parametrized test per comparison site in 1.4, with NFC and NFD on each
  side.
- Sanity checker: files present under the other form are reported as a
  normalization mismatch, not as missing plus orphaned.
- Repair, files: legacy NFD document with files on disk; same-file case on a
  normalization-insensitive path; target already exists; missing file; unreadable
  media root; crash between rename and DB update, then re-run; trashed document;
  document version; archive file.
- Repair, merges: tags that collapse with and without owners; owned versus
  unowned stays separate; parent and child collapsing into one group; document
  holding both tags; custom fields with equal and different `data_type`; select
  fields with equal and different options; a document holding both custom
  fields; remapped ids in each non-FK location; unioned object permissions; the
  relation-coverage test.
- Importer: manifest with both forms fails with the clear message.

## Decisions

- Duplicate named rows are merged, within the owner and unique-constraint rules
  in 2.2, by an opt-in command, not a migration.
- The work ships in two phases. Phase 1 changes no existing data.
- `filename` and `archive_filename` convert only after the repair exists.
- `original_filename` is not backfilled. It may be null, NFC or NFD depending on
  how and when the document was consumed, and nothing uses it as a stored match
  key (the template normalizes it when rendering). The field type normalizes it
  on future writes only, passes `None` through, and SQL lookups against it match
  both forms.

## To verify during planning

The review was done by reading code only, and these points depend on Django or
django-treenode internals that were not run:

- `_meta.get_fields(include_hidden=True)` returns the `related_name="+"`
  relations.
- Which lookups skip `get_prep_value`.
- Whether the `AlterField` for the new field classes is state-only on each
  backend, given `GeneratedField` on `Document`.
- django-treenode's cache field names and how to rebuild them outside the ORM.
- Whether `UiSettings.settings` holds any of the merged ids.
- Whether guardian object permissions are cleaned up on delete in the pinned
  version.
- Every code path that writes `Document.filename`, beyond the ones traced.
