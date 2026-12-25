---
title: Management Commands
description: Command line tools for Paperless-ngx, including the document exporter and importer, retagger, search index and sanity checker.
---

# Management Commands {#management-commands}

Paperless comes with some management commands that perform various maintenance tasks.

With Docker Compose, while paperless is running:

```shell-session
cd /path/to/paperless
docker compose exec webserver <command> <arguments>
```

With docker, while paperless is running:

```shell-session
docker exec -it <container-name> <command> <arguments>
```

Bare metal, which may require `sudo -Hu <paperless_user>`:

```shell-session
cd /path/to/paperless/src
python3 manage.py <command> <arguments>
```

All commands have built-in help, which can be accessed by executing them
with the argument `--help`.

## Document exporter {#exporter}

The document exporter exports all your data (including your settings and database contents) from paperless into a folder for backup or
migration to another DMS.

```
document_exporter target [options]
```

`target` is the folder to which the documents, thumbnails and a `manifest.json` file with all metadata from the database get written. With the
provided docker compose files use `../export`, which is mounted on your host as the folder `export`.

| Option                        | Description                                                                                                                                                           |
| ----------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-c`, `--compare-checksums`   | Compare file checksums to determine whether a file has changed, instead of the modification date and size. This is slower.                                            |
| `-cj`, `--compare-json`       | Only update the manifest and metadata json files if they have changed.                                                                                                |
| `-d`, `--delete`              | Remove files that do not belong to the current export, such as files from deleted documents.                                                                          |
| `-f`, `--use-filename-format` | Use [`PAPERLESS_FILENAME_FORMAT`](configuration.md#PAPERLESS_FILENAME_FORMAT) for exported filenames instead of `[date created] [correspondent] [title].[extension]`. |
| `-na`, `--no-archive`         | Do not export archive files.                                                                                                                                          |
| `-nt`, `--no-thumbnail`       | Do not export thumbnails.                                                                                                                                             |
| `-p`, `--use-folder-prefix`   | Export files in dedicated folders: `archive`, `originals`, `thumbnails` or `json`.                                                                                    |
| `-sm`, `--split-manifest`     | Place information about documents in individual json files.                                                                                                           |
| `-z`, `--zip`                 | Export to a zip file in the target directory.                                                                                                                         |
| `-zn`, `--zip-name`           | Name of the zip file. Defaults to the current local date.                                                                                                             |
| `--zip-compression`           | `stored`, `deflated` (default), `bzip2`, `lzma`, or `zstd`.                                                                                                           |
| `--zip-compression-level`     | `deflated`: 0–9, `bzip2`: 1–9, `zstd`: -22–22. Ignored for `stored` and `lzma`.                                                                                       |
| `--data-only`                 | Only export the database, for example for database upgrades.                                                                                                          |
| `--passphrase`                | Encrypt certain fields in the export. The export cannot be imported without this value.                                                                               |
| `--batch-size`                | Number of records to process per batch (default 500). Lower values reduce peak memory usage.                                                                          |
| `--no-progress-bar`           | Hide the progress bar, for example when using `cron`.                                                                                                                 |

If the target directory already contains an export, only changed and added files are exported. Existing files are not removed unless
`--delete` is specified. Be careful when using it with a directory that contains other files.

!!! tip

    When running the exporter with `cron`, use `docker compose exec -T` to prevent "The input device is not a TTY" errors.

!!! note

    After importing an export created with `--no-archive` or `--no-thumbnail`, the [sanity checker](#sanity-checker) will warn about missing files
    until they are regenerated with [`document_thumbnails`](#thumbnails) or [`document_archiver`](#archiver).

!!! warning

    `zstd` compression requires Python 3.14 or newer on **both** the machine creating the export and any machine importing it.

!!! warning

    With `--use-filename-format`, there may be errors due to your operating system's maximum path lengths. Try adjusting the export
    target or do not use this option.

## Document importer {#importer}

The document importer imports an export created by the [document exporter](#exporter), either a directory or a .zip file.

```shell
document_importer source
```

| Option              | Required | Default | Description                                                                                                  |
| ------------------- | -------- | ------- | ------------------------------------------------------------------------------------------------------------ |
| source              | Yes      | N/A     | The directory containing an export                                                                           |
| `--no-progress-bar` | No       | False   | If provided, the progress bar will be hidden                                                                 |
| `--data-only`       | No       | False   | If provided, only import data, do not import document files or thumbnails                                    |
| `--passphrase`      | No       | N/A     | If your export was encrypted with a passphrase, must be provided                                             |
| `--batch-size`      | No       | 500     | Number of database records inserted per batch. Lower values reduce peak memory usage on very large installs. |

With the provided docker compose files, put the export inside the `export` folder and specify `../export` as the `source`.

Use the same version of Paperless-ngx that created the export.

!!! warning

    The importer should be run against a completely empty installation (database and directories) of Paperless-ngx.
    If using a data only import, only the database must be empty.

## Document retagger {#retagger}

Use the retagger to apply new or changed [matching rules](matching.md#matching) to documents that are already in paperless.

```
document_retagger [options]
```

| Option                  | Description                                                                                                 |
| ----------------------- | ----------------------------------------------------------------------------------------------------------- |
| `-c`, `--correspondent` | Match correspondents                                                                                        |
| `-T`, `--tags`          | Match tags                                                                                                  |
| `-t`, `--document_type` | Match document types                                                                                        |
| `-s`, `--storage_path`  | Match storage paths                                                                                         |
| `-i`, `--inbox-only`    | Only process documents with inbox tags, to leave your already processed documents alone                     |
| `--id-range`            | Only process a range of document ids, e.g. `--id-range 1 100`                                               |
| `--use-first`           | If multiple items match a document use the first one, instead of not assigning any. Does not apply to tags. |
| `-f`, `--overwrite`     | Overwrite already assigned items. This also removes tags that don't match anymore.                          |
| `--suggest`             | Show what would be changed without applying anything                                                        |

At least one of `-c`, `-T`, `-t` or `-s` is required, otherwise the retagger won't do anything.

## Managing the Automatic matching algorithm

The classifier used by the [automatic matching](matching.md#automatic-matching) algorithm is trained regularly by the task scheduler. To train it manually, use:

```
document_create_classifier
```

## Document thumbnails {#thumbnails}

Re-create document thumbnails, either for all documents or for a specific one with `--document <id>`.

```
document_thumbnails [--document <id>] [--processes N]
```

## Managing the document search index {#index}

The search index is automatically updated whenever documents change. However, if the search yields non-existing documents or won't
find anything, you may need to recreate it manually.

```
document_index reindex [--recreate] [--if-needed]
```

- `--recreate` wipes the existing index before rebuilding, for example if the index is corrupted.
- `--if-needed` skips the rebuild if the index is already up to date.

With docker, `document_index reindex --if-needed` runs on every startup. With a bare metal installation, run it after each upgrade and after
changing [`PAPERLESS_SEARCH_LANGUAGE`](configuration.md#PAPERLESS_SEARCH_LANGUAGE).

## Managing the LLM (AI) index {#llm-index}

The [LLM index](ai.md#the-llm-index-rag-and-similar-documents) is updated automatically on the schedule set by
[`PAPERLESS_LLM_INDEX_TASK_CRON`](configuration.md#PAPERLESS_LLM_INDEX_TASK_CRON), but you can manage it manually:

```
document_llmindex {rebuild,update,compact,migrate}
```

- `rebuild` builds the index from scratch. Use this the first time you enable the feature, or after changing the embedding backend or model.
  With the `huggingface` backend, this also checks for a newer revision of the model.
- `update` indexes new and changed documents. This is what the scheduled task runs.
- `compact` reclaims space and optimizes the index.
- `migrate` updates the index after an upgrade, if needed.

## Clearing the database read cache

If the [database read cache](configuration.md#PAPERLESS_DB_READ_CACHE_ENABLED) is enabled, **you must run this command** after making any changes to the
database outside of paperless, such as restoring a database backup or executing SQL statements. Otherwise stale data may be served from the
cache, which **may cause data corruption**.

```
python3 manage.py invalidate_cachalot
```

With docker, use this full command, including `python3 manage.py`.

## Managing filenames {#renamer}

Use this command to move all your files after changing the [filename format](file-names.md#file-name-handling).

!!! warning

    Since this command moves your documents, it is advised to make a backup beforehand.

```
document_renamer
```

## Sanity checker {#sanity-checker}

Paperless has a built-in sanity checker that inspects your document
collection for issues.

- Missing, inaccessible or corrupted original and archive files. Corrupted files are detected by comparing their checksum against what is
  stored in the database.
- Missing or inaccessible thumbnails.
- Documents without any content (warning).
- Files in the media directory that are not referenced by any document (warning).

```
document_sanity_checker
```

Depending on the size of your document archive, this may take some time.

## Fetching e-mail

Paperless fetches [email](email.md) automatically. To process all your mail accounts and rules manually, use:

```
mail_fetcher
```

## Creating archived documents {#archiver}

Create archived PDF/A versions of documents that don't have one yet.

```
document_archiver [--overwrite] [--document <id>]
```

Use `--overwrite` to also re-create existing archived versions, and `--document <id>` to only process a specific document.

!!! note

    This command essentially performs OCR on all your documents again,
    according to your settings. If you run this with
    `PAPERLESS_OCR_MODE=redo`, it will potentially run for a very long time.
    You can cancel the command at any time, since this command will skip
    already archived versions the next time it is run.

## Detecting duplicates {#fuzzy_duplicate}

Paperless-ngx already warns of [exact duplicates](usage.md#duplicate-documents). This command finds documents with similar content, for example a new scan of
an existing document. Other metadata (such as correspondent or type) is not taken into account.

```
document_fuzzy_match [options]
```

| Option      | Required | Default             | Description                                                                                                                    |
| ----------- | -------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| --ratio     | No       | 85.0                | a number between 0 and 100, setting how similar a document must be for it to be reported. Higher numbers mean more similarity. |
| --processes | No       | 1/4 of system cores | Number of processes to use for matching. Setting 1 disables multiple processes                                                 |
| --delete    | No       | False               | If provided, one document of a matched pair above the ratio will be deleted.                                                   |
| --yes       | No       | False               | Skip the confirmation prompt when used with `--delete`.                                                                        |
| --url       | No       | blank               | If an instance URL is provided, the output table will show URLs to each documents instead of the document ID and name.         |

!!! warning

    If providing the `--delete` option, it is highly recommended to have a backup, as there is always the
    chance of deletion of a file you want to keep.

## Prune history (audit log) entries {#prune-history}

Remove [history](usage.md#document-history) entries for documents that no longer exist. New entries are removed automatically along with the document.

```shell
prune_audit_logs
```

## Create superuser {#create-superuser}

```shell
createsuperuser
```
