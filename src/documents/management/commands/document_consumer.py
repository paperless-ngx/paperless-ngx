"""
Document consumer management command.

Watches a consumption directory for new documents and queues them for processing.
Uses watchfiles for efficient file system monitoring with support for both
native OS notifications and polling fallback.
"""

from __future__ import annotations

import logging
from pathlib import Path
from threading import Event
from time import monotonic
from time import sleep

from django import db
from django.conf import settings
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from watchfiles import watch

from documents.consume_folder.filter import ConsumerFilter
from documents.consume_folder.state import ConsumerState
from documents.consume_folder.state import QueuedFile
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentMetadataOverrides
from documents.data_models import DocumentSource
from documents.models import PaperlessTask
from documents.models import Tag
from documents.tasks import consume_file

logger = logging.getLogger("paperless.management.consumer")


def _tags_from_path(filepath: Path, consumption_dir: Path) -> list[int]:
    """
    Walk up the directory tree from filepath to consumption_dir
    and get or create Tag IDs for every directory.

    Returns list of Tag primary keys.
    """
    db.close_old_connections()
    tag_ids: set[int] = set()
    path_parts = filepath.relative_to(consumption_dir).parent.parts

    for part in path_parts:
        tag, _ = Tag.objects.get_or_create(
            name__iexact=part,
            defaults={"name": part},
        )
        tag_ids.add(tag.pk)

    return list(tag_ids)


def _consume_file(
    filepath: Path,
    consumption_dir: Path,
    *,
    subdirs_as_tags: bool,
    expected_checksum: str | None = None,
) -> bool:
    """
    Queue a file for consumption.

    Args:
        filepath: Path to the file to consume.
        consumption_dir: Base consumption directory.
        subdirs_as_tags: Whether to create tags from subdirectory names.
        expected_checksum: If set, the task stops when the content differs.

    Returns:
        True if the file was successfully handed to Celery, False otherwise.
        Callers must not record the file as queued on failure, or it will
        never be retried.
    """
    # Get tags from path if configured
    tag_ids: list[int] | None = None
    if subdirs_as_tags:
        try:
            tag_ids = _tags_from_path(filepath, consumption_dir)
        except Exception:
            logger.exception(f"Error creating tags from path for {filepath}")

    # Queue for consumption
    try:
        logger.info(f"Adding {filepath} to the task queue")
        consume_file.apply_async(
            kwargs={
                "input_doc": ConsumableDocument(
                    source=DocumentSource.ConsumeFolder,
                    original_file=filepath,
                    expected_checksum=expected_checksum,
                ),
                "overrides": DocumentMetadataOverrides(tag_ids=tag_ids),
            },
            headers={"trigger_source": PaperlessTask.TriggerSource.FOLDER_CONSUME},
        )
    except Exception as e:
        # Repeated for each file and retry while the broker is down
        logger.error(f"Error while queuing document {filepath}: {e!r}")
        return False

    return True


class Command(BaseCommand):
    """
    Watch a consumption directory and queue new documents for processing.

    Uses watchfiles for efficient file system monitoring. Supports both
    native OS notifications (inotify on Linux, FSEvents on macOS) and
    polling for network filesystems.
    """

    help = "Watch the consumption directory for new documents"

    # Allows tests to stop the consumer
    stop_flag: Event = Event()

    # How often pending files are checked. A file's last write is also its last
    # event, so only a timer can notice that it has been quiet since.
    tick_ms: int = 1000

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "directory",
            default=None,
            nargs="?",
            help="The consumption directory (defaults to CONSUMPTION_DIR setting)",
        )
        parser.add_argument(
            "--oneshot",
            action="store_true",
            help="Process existing files and exit without watching",
        )

    def handle(self, *args, **options) -> None:
        # Resolve consumption directory
        directory = options.get("directory")
        if not directory:
            directory = getattr(settings, "CONSUMPTION_DIR", None)
        if not directory:
            raise CommandError("CONSUMPTION_DIR is not configured")

        directory = Path(directory).resolve()

        if not directory.exists():
            raise CommandError(f"Consumption directory does not exist: {directory}")

        if not directory.is_dir():
            raise CommandError(f"Consumption path is not a directory: {directory}")

        # Ensure scratch directory exists
        settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

        recursive: bool = settings.CONSUMER_RECURSIVE
        is_oneshot: bool = options.get("oneshot", False)

        name_filter = ConsumerFilter(
            directory,
            ignore_patterns=settings.CONSUMER_IGNORE_PATTERNS,
            ignore_dirs=settings.CONSUMER_IGNORE_DIRS,
        )
        state = ConsumerState(
            name_filter,
            # Polling reports every file in a folder which is moved in. It also
            # reports a folder whenever a file is added to it or removed.
            walk_folders=recursive and settings.CONSUMER_POLLING_INTERVAL <= 0,
            # Oneshot does not wait for files which can't be checked
            stability_delay=0 if is_oneshot else settings.CONSUMER_STABILITY_DELAY,
        )

        if is_oneshot:
            self._process_existing_files(
                directory,
                name_filter,
                state,
                recursive=recursive,
            )
        else:
            self._watch_directory(directory, name_filter, state, recursive=recursive)

        logger.debug("Consumer exiting")

    def _process_existing_files(
        self,
        directory: Path,
        name_filter: ConsumerFilter,
        state: ConsumerState,
        *,
        recursive: bool,
    ) -> None:
        """Queue the finished files in the consumption directory once."""
        logger.info(f"Processing existing files in {directory}")

        state.observe(name_filter.walk(directory, recursive=recursive))
        if state.pending:
            # Two looks, to leave out files which are still being written
            state.tick(monotonic())
            sleep(self.tick_ms / 1000)
            self._queue_ready_files(directory, state, verify_unchanged=False)

        for path in state.pending:
            logger.warning(f"Not consumed, unfinished or failed to queue: {path}")

        logger.info("Oneshot mode: processed existing files, exiting")

    def _watch_directory(
        self,
        directory: Path,
        name_filter: ConsumerFilter,
        state: ConsumerState,
        *,
        recursive: bool,
    ) -> None:
        """Queue files as they are finished, until told to stop."""
        polling_interval: float = settings.CONSUMER_POLLING_INTERVAL
        use_polling = polling_interval > 0

        if use_polling:
            logger.info(
                f"Watching {directory} using polling (interval: {polling_interval}s)",
            )
        else:
            logger.info(f"Watching {directory} using native file system events")

        self.stop_flag.clear()
        scanned = False

        try:
            for changes in watch(
                directory,
                # watchfiles does not yield, not even on a timeout, while only
                # filtered files change. The state applies the filter instead.
                watch_filter=None,
                rust_timeout=self.tick_ms,
                yield_on_timeout=True,
                force_polling=use_polling,
                poll_delay_ms=int(polling_interval * 1000) if use_polling else 0,
                recursive=recursive,
                stop_event=self.stop_flag,
            ):
                if not scanned:
                    # The watcher only exists from the first iteration on, a
                    # file created between an earlier scan and now would be lost
                    state.observe(name_filter.walk(directory, recursive=recursive))
                    scanned = True
                state.observe(path for _, path in changes)
                self._queue_ready_files(directory, state, verify_unchanged=True)
        except KeyboardInterrupt:  # pragma: nocover
            logger.info("Received interrupt, stopping consumer")

    def _queue_ready_files(
        self,
        directory: Path,
        state: ConsumerState,
        *,
        verify_unchanged: bool,
    ) -> None:
        """
        Hand the files which are ready to Celery.

        With verify_unchanged, a file which changes before it is consumed is
        skipped, so there must be a watcher which queues it again.
        """
        for path in state.tick(monotonic()):
            fingerprint = QueuedFile.capture(path)
            if fingerprint is not None and _consume_file(
                filepath=path,
                consumption_dir=directory,
                subdirs_as_tags=settings.CONSUMER_SUBDIRS_AS_TAGS,
                expected_checksum=fingerprint.checksum if verify_unchanged else None,
            ):
                state.mark_queued(path, fingerprint)
            else:
                state.mark_failed(path, monotonic())
