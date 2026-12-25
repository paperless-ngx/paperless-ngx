---
title: Troubleshooting & FAQ
---

# Troubleshooting & FAQ

This page covers some common problems and questions. For anything else, search the
[discussions](https://github.com/paperless-ngx/paperless-ngx/discussions) and
[issues](https://github.com/paperless-ngx/paperless-ngx/issues) on GitHub, or see the user-maintained
[wiki](https://github.com/paperless-ngx/paperless-ngx/wiki), which includes
[platform-specific troubleshooting](https://github.com/paperless-ngx/paperless-ngx/wiki/Platform%E2%80%90Specific-Troubleshooting).

The first place to look is usually the error itself, which you can find under "Tasks" and "Logs" in the web UI or in the output of
the container.

## Adding documents

### Files in the consumption directory are not picked up {#no-files-are-added-by-the-consumer}

- Ensure that the directory you're putting your documents in is the folder paperless is watching. With docker, this is
  set in the `docker-compose.yml` file. Without docker, look at
  [`PAPERLESS_CONSUMPTION_DIR`](configuration.md#PAPERLESS_CONSUMPTION_DIR).
- If files are only picked up at startup, enable polling with
  [`PAPERLESS_CONSUMER_POLLING_INTERVAL`](configuration.md#PAPERLESS_CONSUMER_POLLING_INTERVAL). This is often needed
  for network shares.
- Ensure that the message broker and the task processor are running. Docker does this automatically.

### A file in the consumption directory is not consumed

Paperless leaves a file in place if:

- Its content is not a supported type. The file extension does not matter. The log contains a line starting with `Ignoring` for
  each of these files. Office documents are only supported if
  [Tika is enabled](configuration.md#tika).
- Its name, or the name of a folder it is in, is [ignored](configuration.md#PAPERLESS_CONSUMER_IGNORE_PATTERNS). This includes hidden
  files and temporary names such as `scan.pdf.tmp`.
- It is empty.
- It is a PDF or PNG file which is not completely written yet. If it stays that way, it is consumed anyway after at least 5 minutes, and the
  failure is shown in the task list. With `document_consumer --oneshot` it is always left in place.

### Permission denied errors in the consumption directory

You might encounter errors such as:

```shell-session
The following error occurred while consuming document.pdf: [Errno 13] Permission denied: '/usr/src/paperless/src/../consume/document.pdf'
```

This happens when paperless does not have permission to delete files
inside the consumption directory. Ensure that `USERMAP_UID` and
`USERMAP_GID` are set to the user id and group id you use on the host
operating system, if these are different from `1000`. See [Docker setup](setup.md#docker).

Also ensure that you are able to read and write to the consumption
directory on the host.

### Operation not permitted

```shell-session
chown: changing ownership of '../export': Operation not permitted
```

The container tries to set file ownership on the listed directories, so that the user running paperless has write
permissions to them. This can fail when these directories are on NFS shares, for example. Ensure that `chown` is possible on
these directories.

### Consumer fails with a FileNotFoundError

```
[ERROR] [paperless.consumer] Error while consuming document SCN_0001.pdf: FileNotFoundError: [Errno 2] No such file or directory: '/tmp/ocrmypdf.io.yhk3zbv0/origin.pdf'
```

This probably indicates paperless tried to consume the same file twice, for example because the scanner modifies a file
multiple times as it scans. For files other than PDF and PNG, try setting the
[file stability delay](configuration.md#PAPERLESS_CONSUMER_STABILITY_DELAY) to a larger value.

### Text recognition is poor

Check that [`PAPERLESS_OCR_LANGUAGE`](configuration.md#PAPERLESS_OCR_LANGUAGE) matches the language of your documents.
Languages which are not included by default need to be installed, with docker see
[`PAPERLESS_OCR_LANGUAGES`](configuration.md#PAPERLESS_OCR_LANGUAGES).

### Consumption fails with "Ghostscript PDF/A rendering failed"

OCRmyPDF will fail if it encounters errors during processing. This is intentional as the output archive file may differ in
unexpected or undesired ways from the original. You can set
`PAPERLESS_OCR_USER_ARGS: '{"continue_on_soft_render_error": true}'` to try to 'force' processing documents with this issue.

### 504 Gateway Timeout when adding Office documents {#504-server-error-gateway-timeout-when-adding-office-documents}

Gotenberg, which converts Office documents into PDF documents, has a default timeout of 30 seconds. You can increase it with
a [command flag](https://gotenberg.dev/docs/modules/api#properties), for example in the `docker-compose.yml` file:

```yaml
# The gotenberg chromium route is used to convert .eml files. We do not
# want to allow external content like tracking pixels or even javascript.
command:
  - 'gotenberg'
  - '--chromium-disable-javascript=true'
  - '--chromium-allow-list=^file:///tmp/.*'
  - '--api-timeout=60s'
```

### Automatic matching reports "No training data available" {#classifier-error-no-training-data-available}

The Auto matching algorithm found no documents to learn from. It excludes documents with inbox tags, so verify that there are
documents in your archive without them.

## Database and server

### SQLite database is locked {#log-reports-creating-paperlesstask-failed}

```
[ERROR] [paperless.management.consumer] Creating PaperlessTask failed: db locked
```

Uploading or consuming multiple files at once results in many workers attempting to access the database simultaneously, which
can run into SQLite's concurrency limitations. Consider changing to PostgreSQL if you will often be processing many documents at once.
Otherwise, try increasing the timeout with [`PAPERLESS_DB_OPTIONS`](configuration.md#PAPERLESS_DB_OPTIONS), e.g.
`PAPERLESS_DB_OPTIONS="timeout=30"`.

### Logs show "possible incompatible database column" when deleting documents {#convert-uuid-field}

You may see errors when deleting documents like:

```
Data too long for column 'transaction_id' at row 1
```

This error can occur in installations which have upgraded from a version of Paperless-ngx that used Django 4 (Paperless-ngx versions prior to v2.13.0) with a MariaDB/MySQL database. Due to the backwards-incompatible change in Django 5, the column "documents_document.transaction_id" will need to be re-created, which can be done with a one-time run of the following management command:

```shell-session
$ python3 manage.py convert_mariadb_uuid
```

### MariaDB/MySQL error "Illegal mix of collations"

Consumption or other operations fail with an error like:

```
(1267, "Illegal mix of collations (utf8mb4_general_ci,IMPLICIT) and
(utf8mb4_unicode_ci,IMPLICIT) for operation '='")
```

This happens when the tables in your database do not all use the same
collation. It is most often seen on databases that existed before a
MariaDB/MySQL upgrade: older tables keep their original collation, while
tables created afterwards use the new server default.

To work around it, set the collation your existing tables use (the one in the error
that is not `utf8mb4_unicode_ci`) with
[`PAPERLESS_DB_OPTIONS`](configuration.md#PAPERLESS_DB_OPTIONS):

```bash
PAPERLESS_DB_OPTIONS="collation=utf8mb4_general_ci"
```

To fix it permanently, back up your database, then convert the database and
each table to a single collation and remove the override:

```sql
ALTER DATABASE paperless CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE <table_name> CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### PostgreSQL warns about a "collation version mismatch"

The PostgreSQL log shows a warning like:

```
WARNING:  database "paperless" has a collation version mismatch
DETAIL:  The database was created using collation version 2.36, but the operating system provides version 2.41.
HINT:  Rebuild all objects in this database that use the default collation and run ALTER DATABASE paperless REFRESH COLLATION VERSION, or build PostgreSQL with the right library version.
```

This comes from PostgreSQL, not Paperless-ngx. The `glibc` version that PostgreSQL
runs against changed, and the existing database was created with an older one. With
Docker, `glibc` comes from the PostgreSQL image's Debian base, not the host, so this
commonly happens when a new image is pulled after its base Debian release changed.
If PostgreSQL is installed directly on a host, it uses the host's `glibc` instead.

The warning is not an error and Paperless-ngx keeps working, but the database's text
indexes may be built with outdated sorting rules. To resolve it, back up your
database, then connect to it (for example with `psql -U paperless -d paperless`
inside the database container) and run:

```sql
REINDEX DATABASE paperless;
ALTER DATABASE paperless REFRESH COLLATION VERSION;
```

To avoid this in the future, pin your PostgreSQL image to a specific Debian release,
for example `postgres:18-trixie`, rather than `postgres:18`.

### granian fails to start with "is not a valid port number"

You are likely running using Kubernetes, which automatically creates an
environment variable named `${serviceName}_PORT`. This is
the same environment variable which is used by Paperless to optionally
change the port granian listens on.

To fix this, set [`PAPERLESS_PORT`](configuration.md#PAPERLESS_PORT) again to your desired port, or the
default of 8000.

## Frequently asked questions

### Where are my documents stored?

With docker, your documents are stored inside the docker volume `paperless_media` by default. On Linux, chances are high that this
location is `/var/lib/docker/volumes/paperless_media/_data`.

!!! warning

    Do not mess with this folder. Don't change permissions and don't move
    files around manually. This folder is meant to be entirely managed by
    docker and paperless.

### Can I easily move to another system?

Yes. Your documents are stored as plain files inside the media folder, and paperless never modifies the originals. You can
[configure the filename format](file-names.md#file-name-handling) to give them reasonable names, or use the
[exporter](management-commands.md#exporter) to get your files out.

### Which message broker should I use?

Any broker that implements the Redis protocol will work. The bundled Docker Compose files default to
[Valkey](https://valkey.io/), but Redis itself and other compatible brokers are equally fine.

Existing installs can switch broker implementations in place: point
[`PAPERLESS_REDIS`](configuration.md#PAPERLESS_REDIS) at the new instance and
reuse the same data volume.
