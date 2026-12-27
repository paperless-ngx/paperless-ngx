---
title: Bare Metal
---

# Bare Metal Install {#bare_metal}

The bare metal route gives you more control, but it requires manual installation and operation of all components. For most users,
[Docker](setup.md#docker) is easier to set up and maintain.

## Prerequisites

- Paperless runs on Linux only, Windows is not supported.
- Python 3.11, 3.12, 3.13, or 3.14 is required. Newer versions may work, but some dependencies may not be fully compatible.

## Installation

1.  Install dependencies. On Debian or Ubuntu, for example:

    ```shell-session
    apt install python3 python3-pip python3-dev python3-setuptools python3-wheel build-essential \
      pkg-config fonts-liberation gnupg libmagic-dev poppler-utils \
      libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui libreoffice-draw-nogui \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      unpaper ghostscript icc-profiles-free qpdf libxml2 pngquant zlib1g tesseract-ocr
    ```

    You will also need:

    - `libpq-dev` for PostgreSQL, or `default-libmysqlclient-dev` and `mariadb-client` for MariaDB.
    - The `tesseract-ocr` language packs for your documents (`tesseract-ocr-eng`, `tesseract-ocr-deu`, etc).

2.  Install a Redis-compatible broker (a current release of Valkey or
    Redis) and configure it to start automatically.

3.  Optional: Install `postgresql` and configure a database, user, and
    password for Paperless-ngx. If you do not wish to use PostgreSQL,
    MariaDB and SQLite are available as well.

    !!! note

        On bare-metal installations using SQLite, ensure the [JSON1
        extension](https://code.djangoproject.com/wiki/JSON1Extension) is
        enabled. This is usually the case, but not always.

4.  Create a system user with a new home folder in which you want
    to run Paperless-ngx.

    ```shell-session
    adduser paperless --system --home /opt/paperless --group
    ```

5.  Download a release archive from
    <https://github.com/paperless-ngx/paperless-ngx/releases>. For example:

    ```shell-session
    curl -O -L https://github.com/paperless-ngx/paperless-ngx/releases/download/vX.Y.Z/paperless-ngx-vX.Y.Z.tar.xz
    ```

    Extract the archive with

    ```shell-session
    tar -xf paperless-ngx-vX.Y.Z.tar.xz
    ```

    and copy the contents to the home directory of the user you created
    earlier (`/opt/paperless`).

    !!! note

        If you are updating an existing bare-metal installation rather than
        installing for the first time, see the
        [bare metal update instructions](administration.md#bare-metal-updating)
        instead -- extracting a new release on top of an old one can leave
        behind stale files from the previous version.

    Optional: If you cloned the Git repository, you will need to
    compile the frontend yourself. See [here](development.md#front-end-development)
    and use the `build` step, not `serve`.

6.  Configure Paperless-ngx. See [configuration](configuration.md) for details.
    Edit the included `paperless.conf` and adjust the settings to your
    needs. Required settings for getting Paperless-ngx running are:

    - [`PAPERLESS_REDIS`](configuration.md#PAPERLESS_REDIS) should point to your broker, such as
      `redis://localhost:6379`.
    - [`PAPERLESS_DBENGINE`](configuration.md#PAPERLESS_DBENGINE) should be one of `postgresql`,
      `mariadb`, or `sqlite`. For PostgreSQL and MariaDB also set [`PAPERLESS_DBHOST`](configuration.md#PAPERLESS_DBHOST) to the
      hostname of the database server, and configure port, database name, user and password as necessary.
    - [`PAPERLESS_CONSUMPTION_DIR`](configuration.md#PAPERLESS_CONSUMPTION_DIR) should point to the folder
      that Paperless-ngx should watch for incoming documents.
      Likewise, [`PAPERLESS_DATA_DIR`](configuration.md#PAPERLESS_DATA_DIR) and
      [`PAPERLESS_MEDIA_ROOT`](configuration.md#PAPERLESS_MEDIA_ROOT) define where Paperless-ngx stores its data.
      If needed, these can point to the same directory.
    - [`PAPERLESS_SECRET_KEY`](configuration.md#PAPERLESS_SECRET_KEY) should be a long, random sequence of
      characters. Paperless will not start without it.
    - Set [`PAPERLESS_URL`](configuration.md#PAPERLESS_URL) if you are behind a reverse proxy. This should
      point to your domain.

    You can make many more adjustments, especially for OCR.
    The following options are recommended for most users:

    - Set [`PAPERLESS_OCR_LANGUAGE`](configuration.md#PAPERLESS_OCR_LANGUAGE) to the language most of your
      documents are written in.
    - Set [`PAPERLESS_TIME_ZONE`](configuration.md#PAPERLESS_TIME_ZONE) to your local time zone.

    !!! warning

        Ensure your broker instance [is secured](https://valkey.io/topics/security/).

7.  Create the following directories if they do not already exist:

    - `/opt/paperless/media`
    - `/opt/paperless/data`
    - `/opt/paperless/consume`

    Adjust these paths if you configured different folders.
    Then verify that the `paperless` user has write permissions:

    ```shell-session
    ls -l -d /opt/paperless/media
    ```

    If needed, change the owner with

    ```shell-session
    sudo chown paperless:paperless /opt/paperless/media
    sudo chown paperless:paperless /opt/paperless/data
    sudo chown paperless:paperless /opt/paperless/consume
    ```

8.  Install Python dependencies from `requirements.txt`.

    ```shell-session
    sudo -Hu paperless pip3 install -r requirements.txt
    ```

    This will install all Python dependencies in the home directory of
    the new paperless user.

    !!! tip

        You can use a virtual environment if you prefer. If you do,
        you may need to adjust the example scripts for your virtual
        environment paths.

    !!! tip

        If you use modern Python tooling, such as `uv`, installation will not include
        dependencies for PostgreSQL or MariaDB. You can select those
        extras with `--extra <EXTRA>`, or install all extras with
        `--all-extras`.

9.  Go to `/opt/paperless/src` and execute the following command:

    ```bash
    # This creates the database schema.
    sudo -Hu paperless python3 manage.py migrate

    # This creates the search index.
    sudo -Hu paperless python3 manage.py document_index reindex --if-needed
    ```

10. Optional: Test that Paperless-ngx is working by running

    ```bash
    # Manually starts the webserver
    sudo -Hu paperless python3 manage.py runserver
    ```

    Then point your browser to `http://localhost:8000` if
    accessing from the same device on which Paperless-ngx is installed.
    If accessing from another machine, set up systemd services. You may need
    to set `PAPERLESS_DEBUG=true` in order for the development server to work
    normally in your browser.

    !!! warning

        This is a development server which should not be used in production.
        It is not audited for security, and performance is inferior to
        production-ready web servers.

    !!! tip

        This will not start the consumer. Paperless does this in a separate
        process.

11. Set up systemd services to run Paperless-ngx automatically. You may use
    the service definition files included in the `scripts` folder as a
    starting point.

    Paperless needs:

    - The `webserver` script to run the webserver.
    - The `consumer` script to watch the input folder.
    - The `taskqueue` script for background workers (document consumption, etc.).
    - The `scheduler` script for periodic tasks such as email checking.

    !!! note

        The `socket` script enables `granian` to run on port 80 without
        root privileges. For this you need to uncomment the
        `Require=paperless-webserver.socket` in the `webserver` script
        and configure `granian` to listen on port 80 (set `GRANIAN_PORT`).

    These services rely on the broker and optionally the database server, but
    don't need to be started in any particular order. The example files
    depend on the broker being started. If you use a database server, you
    should add additional dependencies.

    !!! note

        For instructions on using a reverse proxy,
        [see the wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Using-a-Reverse-Proxy-with-Paperless-ngx#).

    !!! warning

        If Celery won't start, check the status of `paperless-task-queue.service` and `paperless-scheduler.service` with
        `systemctl status`. You may need to change the path in the files, for example:
        `ExecStart=/opt/paperless/.local/bin/celery --app paperless worker --loglevel INFO`

**Optional: Install the [jbig2enc](https://ocrmypdf.readthedocs.io/en/latest/jbig2.html) encoder.**
This will reduce the size of generated PDF documents. You'll most likely need to compile it yourself, because binary packages are not available for most distributions.

## After installation

Your Paperless-ngx instance should now be accessible at `http://localhost:8000` (or similar, depending on your configuration).
When you first access the web interface you will be prompted to create a [superuser](permissions.md#superusers) account.
