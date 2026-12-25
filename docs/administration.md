---
title: Administration
description: Back up, restore and update your Paperless-ngx installation.
---

# Administration

## Making backups {#backup}

Before making a backup, make sure that paperless is not actively consuming documents.

The [document exporter](management-commands.md#exporter) exports all your documents, thumbnails, metadata, and database contents to a folder,
which you can import into a fresh instance of paperless. It can also update an existing export, so incremental backups with
`rsync` are possible.

API tokens are not included and will need to be re-generated after importing.

!!! caution

    An export should be imported with the same version of paperless that created it. The export contains an exact image of
    the database, and migrations may change the database layout.

With docker, you can instead back up the docker volumes. These usually reside within `/var/lib/docker/volumes` on the host and you need to be
root in order to access them.

- `paperless_media`: This is where your documents are stored.
- `paperless_data`: This is where auxiliary data is stored. This folder also contains the SQLite database, if you use it.
- `paperless_pgdata`: Exists only if you use PostgreSQL and contains the database.
- `paperless_dbdata`: Exists only if you use MariaDB and contains the database.

With a bare metal installation, back up the entire paperless folder and, when using PostgreSQL or MariaDB, the database.

### Restoring {#migrating-restoring}

Restore an export with the [document importer](management-commands.md#importer). For other backups, restore any volumes, folders and database
copies you created in the steps above.

## Updating Paperless {#updating}

!!! warning

    Upgrading to v3 is only possible from v2.20.15 and includes some breaking changes. If you are using an older version, upgrade to v2.20.15
    first and then follow the [v3 migration guide](migration-v3.md).

Before updating, check the [release notes](https://github.com/paperless-ngx/paperless-ngx/releases), make sure no active processes (like
consumption) are running, and [make a backup](#backup).

### Docker Route {#docker-updating}

```shell-session
cd /path/to/paperless
docker compose down
docker compose pull
docker compose up -d
```

This will also apply any new database migrations. If you built the image yourself, run `git pull` and `docker compose build` instead of
`docker compose pull`.

The Docker Compose files use the `latest` version, which is always the latest stable release. To only receive bugfix releases, for example
when using an automatic updater, you can pin your install to a release series in `docker-compose.yml`:

```
image: ghcr.io/paperless-ngx/paperless-ngx:3.6
```

### Bare Metal Route {#bare-metal-updating}

!!! warning

    Do not extract a new release on top of an existing installation. Leftover files from the old version, such as superseded database
    migrations, can cause errors like `NodeNotFoundError` during `manage.py migrate`.

    Remove the previous source tree first (everything except your `media`, `data`, and `consume` directories and your
    `paperless.conf`/`.env`), or unpack into a fresh directory and move your data and configuration over. Installations updated
    via `git pull` are not affected.

After unpacking the new release:

1.  Check whether any new [dependencies](bare-metal.md) are required.

2.  Update python requirements. Keep in mind to activate your virtual
    environment before that, if you use one.

    ```shell-session
    pip install -r requirements.txt
    ```

3.  Migrate the database.

    ```shell-session
    cd src
    python3 manage.py migrate # (1)
    ```

    1.  Including `sudo -Hu <paperless_user>` may be required

4.  Rebuild the search index if needed.

    ```shell-session
    cd src
    python3 manage.py document_index reindex --if-needed
    ```

5.  Migrate the LLM index if needed.

    ```shell-session
    cd src
    python3 manage.py document_llmindex migrate
    ```

    Both index commands do nothing if the index is already up to date.

### Database Upgrades

Paperless-ngx is compatible with Django-supported versions of PostgreSQL and MariaDB and it is generally
safe to update them to newer versions. However, you should always take a backup and follow
the instructions from your database's documentation for how to upgrade between major versions.

!!! note

    As of Paperless-ngx v2.18, the minimum supported version of PostgreSQL is 14.

For PostgreSQL, refer to [Upgrading a PostgreSQL Cluster](https://www.postgresql.org/docs/current/upgrading.html).

For MariaDB, refer to [Upgrading MariaDB](https://mariadb.com/kb/en/upgrading/)

You may also use the [exporter and importer](management-commands.md#exporter) with the `--data-only` flag, after creating a new database with the updated version of PostgreSQL or MariaDB.

!!! warning

    You should not change any settings, especially paths, when doing this or there is a
    risk of data loss
