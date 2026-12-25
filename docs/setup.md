---
title: Setup
description: Install Paperless-ngx with Docker Compose or the installation script, plus tips for less powerful devices.
---

# Installation

Choose the installation route that best fits your setup:

| Route                                                                                                             | Best for                                                                            | Effort |
| ----------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | ------ |
| [Installation script](#docker_script)                                                                             | Fastest first-time setup with guided prompts (recommended for most users)           | Low    |
| [Docker Compose templates](#docker)                                                                               | Manual control over compose files and settings                                      | Medium |
| [Bare metal](bare-metal.md)                                                                                       | Advanced setups, packaging, and development-adjacent workflows                      | High   |
| [Hosted providers (wiki)](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#hosting-providers) | Managed hosting options maintained by the community &mdash; check details carefully | Varies |

To upgrade an existing installation see [updating](administration.md#updating), or to switch from Paperless-ng or another version of
Paperless see [migrating](migration.md).

## Installation Script {#docker_script}

The script asks a few configuration questions, then creates the required files, pulls the image, starts the containers, and creates your
[superuser](permissions.md#superusers) account. In short, it automates the [Docker Compose setup](#docker) described below.

#### Prerequisites

- Docker and Docker Compose must be [installed](https://docs.docker.com/engine/install/){:target="\_blank"}.
- macOS users will need [GNU sed](https://formulae.brew.sh/formula/gnu-sed) with support for running as `sed` as well as [wget](https://formulae.brew.sh/formula/wget).

#### Run the installation script

```shell-session
bash -c "$(curl --location --silent --show-error https://raw.githubusercontent.com/paperless-ngx/paperless-ngx/main/install-paperless-ngx.sh)"
```

_If piping into a shell directly from the internet makes you nervous, inspect [the script](https://github.com/paperless-ngx/paperless-ngx/blob/main/install-paperless-ngx.sh) first!_

#### After installation

Paperless-ngx should be available at `http://127.0.0.1:8000` (or similar,
depending on your configuration) and you will be able to login with the
credentials you provided during the installation script.

## Docker Compose Install {#docker}

#### Prerequisites

- Docker and Docker Compose must be [installed](https://docs.docker.com/engine/install/){:target="\_blank"}.

#### Installation

1.  Go to the [/docker/compose directory on the project
    page](https://github.com/paperless-ngx/paperless-ngx/tree/main/docker/compose){:target="\_blank"}
    and download one `docker-compose.*.yml` file for your preferred
    database backend. Save it in a local directory as `docker-compose.yml`.
    Also download `docker-compose.env` and `.env` into that same directory.

    If you want to enable optional support for Office and other documents, download a
    file with `-tika` in the file name.

    !!! tip

        For new installations, it is recommended to use PostgreSQL as the
        database backend.

2.  Modify `docker-compose.yml` as needed. For example, you may want to
    change the paths for `consume`, `media`, and other directories to
    use bind mounts.
    Find the line that specifies where to mount the directory, e.g.:

    ```yaml
    - ./consume:/usr/src/paperless/consume
    ```

    Replace the part _before_ the colon with your local directory:

    ```yaml
    - /home/user/paperless-inbox:/usr/src/paperless/consume
    ```

    You may also want to change the default port that the webserver will
    use from the default (8000) to something else, e.g. for port 8010:

    ```yaml
    ports:
      - 8010:8000
    ```

3.  Set [`PAPERLESS_SECRET_KEY`](configuration.md#PAPERLESS_SECRET_KEY) in `docker-compose.env` to a long, random value. Paperless will not
    start without it. For example, you can generate one with:

    ```shell-session
    openssl rand -base64 48
    ```

    You can also add any other [configuration options](configuration.md) you need, such as
    [`PAPERLESS_TIME_ZONE`](configuration.md#PAPERLESS_TIME_ZONE), [`PAPERLESS_OCR_LANGUAGE`](configuration.md#PAPERLESS_OCR_LANGUAGE) for the language
    most of your documents are written in, or [`PAPERLESS_URL`](configuration.md#PAPERLESS_URL) if you are using a reverse proxy.

    You may also need to set `USERMAP_UID` and `USERMAP_GID` to
    the UID and GID of your user on the host system. Use `id -u` and
    `id -g` to get these values. This ensures both the container and the
    host user can write to the consumption directory. If your UID and
    GID are `1000` (the default for the first normal user on many
    systems), no changes are needed.

    !!! note

        You can utilize Docker secrets for configuration settings by
        appending `_FILE` to configuration values. For example [`PAPERLESS_DBUSER`](configuration.md#PAPERLESS_DBUSER)
        can be set using `PAPERLESS_DBUSER_FILE=/var/run/secrets/password.txt`.

4.  Run `docker compose pull`. This pulls the image from the GitHub container registry
    by default, but you can pull from Docker Hub by changing the `image`
    line to `image: paperlessngx/paperless-ngx:latest`.

5.  Run `docker compose up -d`. This will create and start the necessary containers.

#### After installation

Your Paperless-ngx instance should now be accessible at
`http://127.0.0.1:8000` (or similar, depending on your configuration).
When you first access the web interface, you will be prompted to create
a [superuser](permissions.md#superusers) account.

!!! info

    Because superuser accounts have full access to all objects and documents, you may want to create a separate user account for daily use.

#### Optional Advanced Compose Configurations {#advanced_compose data-toc-label="Advanced Compose Configurations"}

**Rootless**

!!! warning

    It is not possible to run the container rootless if additional languages are specified via `PAPERLESS_OCR_LANGUAGES`.

If you want to run Paperless as a rootless container, set `user:` in `docker-compose.yml` to the UID and GID of your host user (use `id -u` and `id -g` to find these values). The container process starts directly as that user with no internal privilege remapping. Any UID and GID is supported:

```yaml
webserver:
  image: ghcr.io/paperless-ngx/paperless-ngx:latest
  user: '1000:1000'
```

Do not combine this with `USERMAP_UID` or `USERMAP_GID`, which are intended for the non-rootless case described in step 3.

**File systems without inotify support (e.g. NFS)**

Some file systems, such as NFS network shares, don't support file system
notifications with `inotify`. When the consumption directory is on such a
file system, Paperless-ngx will not pick up new files with the default
configuration. Set [`PAPERLESS_CONSUMER_POLLING_INTERVAL`](configuration.md#PAPERLESS_CONSUMER_POLLING_INTERVAL)
to a positive number to enable polling and disable native filesystem notifications.

## Running Paperless-ngx on less powerful devices {#less-powerful-devices data-toc-label="Less Powerful Devices"}

Paperless runs on Raspberry Pi. Some tasks can be slow on lower-powered
hardware, but a few settings can improve performance:

- Stick with SQLite to save some resources. See [troubleshooting](troubleshooting.md#log-reports-creating-paperlesstask-failed)
  if you encounter issues with SQLite locking.
- If you do not need the filesystem-based consumer, consider disabling it
  entirely by setting [`PAPERLESS_CONSUMER_DISABLE`](configuration.md#PAPERLESS_CONSUMER_DISABLE) to `true`.
- Consider setting [`PAPERLESS_OCR_PAGES`](configuration.md#PAPERLESS_OCR_PAGES) to 1, so that Paperless
  OCRs only the first page of your documents. In most cases, this page
  contains enough information to be able to find it.
- [`PAPERLESS_TASK_WORKERS`](configuration.md#PAPERLESS_TASK_WORKERS) and [`PAPERLESS_THREADS_PER_WORKER`](configuration.md#PAPERLESS_THREADS_PER_WORKER) are
  configured to use all cores. If paperless is sluggish during consumption, lower these settings to leave some computing power for
  other tasks.
- Keep [`PAPERLESS_OCR_MODE`](configuration.md#PAPERLESS_OCR_MODE) at its default value `auto` and consider
  OCRing your documents before feeding them into Paperless. Some
  scanners are able to do this!
- Set [`PAPERLESS_ARCHIVE_FILE_GENERATION`](configuration.md#PAPERLESS_ARCHIVE_FILE_GENERATION) to `never` to skip archive
  file generation entirely, saving disk space at the cost of in-browser PDF/A viewing.
- If you want to perform OCR on the device, consider using
  `PAPERLESS_OCR_CLEAN=none`. This will speed up OCR times and use
  less memory at the expense of slightly worse OCR results.
- If using Docker, consider setting [`PAPERLESS_WEBSERVER_WORKERS`](configuration.md#PAPERLESS_WEBSERVER_WORKERS) to 1. This will save some memory.

!!! note

    Training the [automatic matching algorithm](matching.md#automatic-matching) can take quite a bit of time, but
    is skipped if your data has not changed. If it uses too much CPU time, change how often it runs with
    [`PAPERLESS_TRAIN_TASK_CRON`](configuration.md#PAPERLESS_TRAIN_TASK_CRON).

## Additional considerations

The wiki has user-maintained documentation for:

- [Using a reverse proxy with Paperless-ngx](https://github.com/paperless-ngx/paperless-ngx/wiki/Using-a-Reverse-Proxy-with-Paperless-ngx)
- [Using security tools like Fail2ban with Paperless-ngx](https://github.com/paperless-ngx/paperless-ngx/wiki/Using-Security-Tools-with-Paperless-ngx)

If you want to customize the Docker image, see [building the Docker image](development.md#docker_build).
