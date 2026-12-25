---
title: Advanced Topics
description: Remote OCR, pre- and post-consumption scripts, third-party parser plugins, encrypted emails and other advanced Paperless-ngx topics.
---

# Advanced Topics

## Remote OCR {#remote-ocr}

!!! important

    This feature is disabled by default and will always remain strictly "opt-in".

Paperless-ngx can use a remote service instead of the local OCR engine. At the moment, this is limited to
[Microsoft's Azure "Document Intelligence" service](https://azure.microsoft.com/en-us/products/ai-services/ai-document-intelligence), which is a paid
service (with a free tier) that requires an Azure account and is not affiliated with Paperless-ngx in any way. When enabled, your documents are
sent to Azure for processing. Consider the costs as well as any file size or page limitations.

See [configuration](configuration.md#PAPERLESS_REMOTE_OCR_ENGINE) for how to enable it.

By default, every document of a supported file type is sent to the remote engine. To use it more selectively, set the
[remote OCR mode](configuration.md#PAPERLESS_REMOTE_OCR_MODE) to `workflow_only`. Documents are then processed locally
unless a [remote OCR workflow action](workflows.md#workflow-action-remote-ocr) enables it for them, so you can limit the remote
engine to particular documents.

Setting the mode to `workflow_only` also allows the **Reprocess** actions to selectively use remote OCR for individual documents.

## Hooking into the consumption process {#consume-hooks}

Paperless can execute your own scripts just before or after a document is consumed. Put the script somewhere that Paperless can read & execute, and
set its path with [`PAPERLESS_PRE_CONSUME_SCRIPT`](configuration.md#PAPERLESS_PRE_CONSUME_SCRIPT) or
[`PAPERLESS_POST_CONSUME_SCRIPT`](configuration.md#PAPERLESS_POST_CONSUME_SCRIPT). The output and exit code of the script are written to the webserver log.

If you only want to change metadata or notify another service, [workflows](workflows.md) are usually easier.

!!! info

    Consumption waits for your script to finish. If you want things to run asynchronously, you'll have to fork the process in your script and exit.

### Pre-consumption script {#pre-consume-script}

Executed after the consumer sees a new document in the consumption
folder, but before any processing of the document is performed. This
script can access the following relevant environment variables set:

| Environment Variable    | Description                                                  |
| ----------------------- | ------------------------------------------------------------ |
| `DOCUMENT_SOURCE_PATH`  | Original path of the consumed document                       |
| `DOCUMENT_WORKING_PATH` | Path to a copy of the original that consumption will work on |
| `TASK_ID`               | UUID of the task used to process the new document (if any)   |

!!! note

    Pre-consume scripts which modify the document should only change
    the `DOCUMENT_WORKING_PATH` file or a second consume task may
    be triggered, leading to failures as two tasks work on the
    same document path

!!! warning

    If your script modifies `DOCUMENT_WORKING_PATH` in a non-deterministic
    way, this may allow duplicate documents to be stored

For example, this script would run [pdf2pdfocr.py](https://github.com/LeoFCardoso/pdf2pdfocr) on each document before it is consumed:

```bash
#!/usr/bin/env bash
pdf2pdfocr.py -i "${DOCUMENT_WORKING_PATH}"
```

### Post-consumption script {#post-consume-script}

Executed after the consumer has successfully processed a document and
has moved it into paperless. It receives the following environment
variables:

| Environment Variable         | Description                                    |
| ---------------------------- | ---------------------------------------------- |
| `DOCUMENT_ID`                | Database primary key of the document           |
| `DOCUMENT_FILE_NAME`         | Formatted filename, not including paths        |
| `DOCUMENT_TYPE`              | The document type (if any)                     |
| `DOCUMENT_CREATED`           | Date & time when document created              |
| `DOCUMENT_MODIFIED`          | Date & time when document was last modified    |
| `DOCUMENT_ADDED`             | Date & time when document was added            |
| `DOCUMENT_SOURCE_PATH`       | Path to the original document file             |
| `DOCUMENT_ARCHIVE_PATH`      | Path to the generated archive file (if any)    |
| `DOCUMENT_THUMBNAIL_PATH`    | Path to the generated thumbnail                |
| `DOCUMENT_DOWNLOAD_URL`      | URL for document download                      |
| `DOCUMENT_THUMBNAIL_URL`     | URL for the document thumbnail                 |
| `DOCUMENT_OWNER`             | Username of the document owner (if any)        |
| `DOCUMENT_CORRESPONDENT`     | Assigned correspondent (if any)                |
| `DOCUMENT_TAGS`              | Comma separated list of tags applied (if any)  |
| `DOCUMENT_ORIGINAL_FILENAME` | Filename of original document                  |
| `TASK_ID`                    | Task UUID used to import the document (if any) |

The script can be in any language. A simple shell script example:

```bash title="post-consumption-example"
--8<-- "./scripts/post-consumption-example.sh"
```

!!! note

    The post consumption script cannot cancel the consumption process.

!!! warning

    The post consumption script should not modify the document files
    directly.

### Docker {#docker-consume-hooks}

When using Docker, pass the scripts into the container via a host mount in your `docker-compose.yml`:

```yaml
...
webserver:
  ...
  volumes:
    ...
    - /home/paperless-ngx/scripts:/path/in/container/scripts/ # (1)!
  environment: # (3)!
    ...
    PAPERLESS_POST_CONSUME_SCRIPT: /path/in/container/scripts/post-consumption-example.sh # (2)!
...
```

1. The external scripts directory is mounted to a location inside the container.
2. The internal location of the script is used to set the script to run
3. This can also be set in `docker-compose.env`

Troubleshooting:

- Monitor the Docker Compose log
  `cd ~/paperless-ngx; docker compose logs -f`
- Check your script's permission e.g. in case of permission error
  `sudo chmod 755 post-consumption-example.sh`
- Pipe your script's output to a log file e.g.
  `echo "${DOCUMENT_ID}" | tee --append /usr/src/paperless/scripts/post-consumption-example.log`

## Installing third-party parser plugins {#parser-plugins}

Third-party parser plugins extend Paperless-ngx to support additional file
formats. A plugin is a Python package that advertises itself under the
`paperless_ngx.parsers` entry point group. Refer to the
[developer documentation](development.md#making-custom-parsers) for how to
create one, or see the wiki for a community-maintained list of
[parser plugins](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#parser-plugins).

!!! warning "Third-party plugins are not officially supported"

    The Paperless-ngx maintainers do not provide support for third-party
    plugins. Issues caused by or requiring changes to a third-party plugin
    will be closed without further investigation. Always reproduce problems
    with all plugins removed before filing a bug report.

### Docker

Use a [custom container initialization script](#custom-container-initialization)
to install the package before the webserver starts. Create a shell script and
mount it into `/custom-cont-init.d`:

```bash
#!/bin/bash
# /path/to/my/scripts/install-parsers.sh

pip install my-paperless-parser-package
```

Mount it in your `docker-compose.yml`:

```yaml
services:
  webserver:
    # ...
    volumes:
      - /path/to/my/scripts:/custom-cont-init.d:ro
```

The script runs as `root` before the webserver starts, so the package will be
available when Paperless-ngx discovers plugins at startup.

### Bare metal

Install the package into the same Python environment that runs Paperless-ngx.
If you followed the standard bare-metal install guide, that is the `paperless`
user's environment:

```bash
sudo -Hu paperless pip3 install my-paperless-parser-package
```

If you are using `uv` or a virtual environment, activate it first and then run:

```bash
uv pip install my-paperless-parser-package
# or
pip install my-paperless-parser-package
```

Restart all Paperless-ngx services after installation so the new plugin is
discovered.

### Verifying installation

On the next startup, check the application logs for a line confirming
discovery:

```
Loaded third-party parser 'My Parser' v1.0.0 by Acme Corp (entrypoint: 'my_parser').
```

If this line does not appear, verify that the package is installed in the
correct environment and that its `pyproject.toml` declares the
`paperless_ngx.parsers` entry point.

## Custom Container Initialization

The Docker image can run your own shell scripts during startup, for example to install additional tools or Python packages. Mount a folder containing
your scripts to `/custom-cont-init.d`. For security, the folder and the scripts must be owned by `root` and only be writable by `root`.

Scripts are run by the `root` user before the webserver starts. To switch users, use `gosu` instead of `sudo`.

!!! warning

    You could break functionality or lose data with this. If you experience issues, please disable any custom scripts and try again
    before reporting an issue.

For example, using Docker Compose:

```yaml
services:
  # ...
  webserver:
    # ...
    volumes:
      - /path/to/my/scripts:/custom-cont-init.d:ro # (1)!
```

1. Note the `:ro` tag means the folder will be mounted as read only. This is for extra security against changes

## Decryption of encrypted emails before consumption {#gpg-decryptor}

Paperless-ngx can be configured to decrypt gpg encrypted emails before consumption.

### Requirements

You need a recent version of `gpg-agent >= 2.1.1` installed on your host.
Your host needs to be setup for decrypting your emails via `gpg-agent`, see this [tutorial](https://www.digitalocean.com/community/tutorials/how-to-use-gpg-to-encrypt-and-sign-messages#encrypt-and-decrypt-messages-with-gpg) for instance.
Test your setup and make sure that you can encrypt and decrypt files using your key

```
gpg --encrypt --armor -r person@email.com name_of_file
gpg --decrypt name_of_file.asc
```

### Setup

First, enable the [PAPERLESS_ENABLE_GPG_DECRYPTOR environment variable](configuration.md#PAPERLESS_ENABLE_GPG_DECRYPTOR).

Then determine your local `gpg-agent` socket by invoking

```
gpgconf --list-dir agent-socket
```

on your host. A possible output is `~/.gnupg/S.gpg-agent`.
Also find the location of your public keyring.

If using docker, you'll need to add the following volume mounts to your `docker-compose.yml` file:

```yaml
webserver:
  volumes:
    - /home/user/.gnupg/pubring.gpg:/usr/src/paperless/.gnupg/pubring.gpg
    - <path to gpg-agent socket>:/usr/src/paperless/.gnupg/S.gpg-agent
```

For a 'bare-metal' installation no further configuration is necessary. If you
want to use a separate `GNUPG_HOME`, you can do so by configuring the [PAPERLESS_EMAIL_GNUPG_HOME environment variable](configuration.md#PAPERLESS_EMAIL_GNUPG_HOME).

### Troubleshooting

- Make sure, that `gpg-agent` is running on your host machine
- Make sure, that encryption and decryption works from inside the container using the `gpg` commands from above.
- Check that all files in `/usr/src/paperless/.gnupg` have correct permissions

```shell
paperless@9da1865df327:~/.gnupg$ ls -al
drwx------ 1 paperless paperless   4096 Aug 18 17:52 .
drwxr-xr-x 1 paperless paperless   4096 Aug 18 17:52 ..
srw------- 1 paperless paperless      0 Aug 18 17:22 S.gpg-agent
-rw------- 1 paperless paperless 147940 Jul 24 10:23 pubring.gpg
```

## Celery Monitoring {#celery-monitoring}

[Flower](https://flower.readthedocs.io/en/latest/index.html) can be used to view more detailed information about the celery workers used for
asynchronous tasks, including currently running, queued and completed tasks. It can also export metrics to Prometheus.

Flower can be enabled with the setting [PAPERLESS_ENABLE_FLOWER](configuration.md#PAPERLESS_ENABLE_FLOWER).
To configure Flower further, create a `flowerconfig.py` and
place it into the `src/paperless` directory. For a Docker
installation, you can use volumes to accomplish this:

```yaml
services:
  # ...
  webserver:
    environment:
      - PAPERLESS_ENABLE_FLOWER=true
    ports:
      - 5555:5555 # (2)!
    # ...
    volumes:
      - /path/to/my/flowerconfig.py:/usr/src/paperless/src/paperless/flowerconfig.py:ro # (1)!
```

1. Note the `:ro` tag means the file will be mounted as read only.
2. By default, Flower runs on port 5555, but this can be configured.

## MySQL Caveats {#mysql-caveats}

### Case Sensitivity

The database interface does not provide a method to configure a MySQL
database to be case-sensitive. A case-**in**sensitive database prevents a user from creating a
tag `Name` and `NAME` as they are considered the same.

However, there is a downside to turning on case sensitivity, as it also makes searches case-sensitive,
so for example a document with the title `Invoice` won't be found when searching for `invoice`.

Per Django documentation, making a database case-sensitive requires manual intervention.
To enable case sensitive tables, you can execute the following command
against each table:

`ALTER TABLE <table_name> CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;`

You can also set the default for new tables (this does NOT affect
existing tables) with:

`ALTER DATABASE <db_name> CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;`

!!! warning

    Using mariadb version 10.4+ is recommended. Using the `utf8mb3` character set on
    an older system may fix issues that can arise while setting up Paperless-ngx but
    `utf8mb3` can cause issues with consumption (where `utf8mb4` does not).

For more information on this topic, you can refer to [this](https://code.djangoproject.com/ticket/9682) Django issue.

### Missing timezones

MySQL as well as MariaDB do not have any timezone information by default (though some
docker images such as the official MariaDB image take care of this for you) which will
cause unexpected behavior with date-based queries.

To fix this, execute one of the following commands:

MySQL: `mysql_tzinfo_to_sql /usr/share/zoneinfo | mysql -u root mysql -p`

MariaDB: `mariadb-tzinfo-to-sql /usr/share/zoneinfo | mariadb -u root mysql -p`

## Automatic recovery of invalid PDFs {#pdf-recovery}

Paperless will attempt to "clean" certain invalid PDFs with `qpdf` before processing if, for example, the mime_type
detection is incorrect. This can happen if the PDF is not properly formatted or contains errors.
