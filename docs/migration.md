---
title: Migrating
description: Move to Paperless-ngx from Paperless-ng, the original Paperless project or the LinuxServer.io Docker image.
---

# Migrating to Paperless-ngx

You can migrate to Paperless-ngx from Paperless-ng, from the original Paperless project or from the LinuxServer.io image.

!!! warning

    Paperless-ngx v3 can only be upgraded to from v2.20.15. The steps below therefore migrate to v2.20.15 first. Once that is
    running, follow the [v3 migration guide](migration-v3.md).

As with any major change, take a full backup first.

## From Paperless-ng {#migration_ng}

Paperless-ngx is a drop-in replacement for Paperless-ng. With Docker Compose, edit `docker-compose.yml` and change:

```
image: jonaswinkler/paperless-ng:latest
```

to

```
image: ghcr.io/paperless-ngx/paperless-ngx:2.20.15
```

and then run `docker compose up -d`, which will pull the new image and recreate the container.

With a bare metal installation, install the
[v2.20.15 release](https://github.com/paperless-ngx/paperless-ngx/releases/tag/v2.20.15) and follow the
[update instructions](administration.md#bare-metal-updating).

## From Paperless {#migration_paperless}

The layout of the folder structure for your documents and data remains the same, so you can plug your old Docker volumes into
Paperless-ngx and expect it to find everything where it should be. These steps are for Docker installations:

1.  Stop Paperless with `docker compose down`.

2.  Download `docker-compose.sqlite.yml`, `docker-compose.env` and `.env` from
    [v2.20.15](https://github.com/paperless-ngx/paperless-ngx/tree/v2.20.15/docker/compose), and save the first as `docker-compose.yml`.
    This adds the message broker that Paperless-ngx requires. If you want to switch to PostgreSQL, do that after the migration.

    !!! warning

        The `.env` file sets the project name for Docker Compose to `paperless`, which also defines the names of the volumes. If
        Paperless-ngx is not using your old volumes, check their names with

        ```shell-session
        docker volume ls | grep _data
        ```

        and adjust the project name so that it matches the part before `_data`.

3.  Set the image version in `docker-compose.yml` to `2.20.15`, and adjust it and `docker-compose.env` to your needs, see
    [Docker setup](setup.md#docker).

4.  Migrate your database and create the search index:

    ```shell-session
    docker compose run --rm webserver document_index reindex
    ```

5.  Start Paperless-ngx with `docker compose up -d`.

If you are always redirected to `/admin`, clear your browser cache. The original Paperless installed a permanent redirect.

## From the LinuxServer.io Docker image {#migration_lsio}

1.  Stop and remove the Paperless container.
2.  If `REDIS_URL` is set, change it to [`PAPERLESS_REDIS`](configuration.md#PAPERLESS_REDIS). Otherwise, add a broker service as in
    [the example compose files](https://github.com/paperless-ngx/paperless-ngx/tree/main/docker/compose) and set `PAPERLESS_REDIS` to point to it.
3.  Change the other environment variables:

    | Setting                                                         | Value                       |
    | --------------------------------------------------------------- | --------------------------- |
    | `USERMAP_UID`                                                   | The value of `PUID`, if set |
    | `USERMAP_GID`                                                   | The value of `PGID`, if set |
    | [`PAPERLESS_TIME_ZONE`](configuration.md#PAPERLESS_TIME_ZONE)   | The value of `TZ`           |
    | [`PAPERLESS_DATA_DIR`](configuration.md#PAPERLESS_DATA_DIR)     | `/config`                   |
    | [`PAPERLESS_MEDIA_ROOT`](configuration.md#PAPERLESS_MEDIA_ROOT) | `/data/media`               |

4.  Change `image:` to `ghcr.io/paperless-ngx/paperless-ngx:2.20.15`.
5.  Start the containers as before.
