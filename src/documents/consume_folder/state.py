"""
Tracks the files in the consume folder from when they appear until they are
queued, using only what is on disk to decide when a file is finished.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Final
from typing import NamedTuple

import magic

from documents.consume_folder.completeness import Completeness
from documents.consume_folder.completeness import check_completeness
from documents.parsers import is_consumable
from documents.parsers import is_recoverable_pdf
from documents.utils import compute_checksum

if TYPE_CHECKING:
    from collections.abc import Iterable

    from documents.consume_folder.filter import ConsumerFilter

logger = logging.getLogger("paperless.management.consumer")

# Seconds a file which looks truncated may stay unchanged before it is queued
# anyway, so that it fails where the user can see it. Longer than any pause
# reported for a scanner.
MIN_INCOMPLETE_CEILING: Final[float] = 300.0

# Seconds before a file which could not be queued is tried again. There is no
# limit on the tries, the cause is nearly always a broker which is down.
RETRY_DELAY: Final[float] = 60.0


@dataclass(frozen=True, slots=True)
class QueuedFile:
    """
    Fingerprint of a file handed to Celery.

    A polling watcher reports a file deleted and replaced between two polls as
    a modification, so the path alone can't tell a stray event on the queued
    file (GH #13511) from a new file reusing its name (GH #14965).
    """

    size: int
    mtime_ns: int
    checksum: str

    @classmethod
    def capture(cls, path: Path) -> QueuedFile | None:
        """Fingerprint the file at path, or None if it can't be read."""
        try:
            stat = path.stat()
            checksum = compute_checksum(path)
        except OSError as e:
            logger.warning(f"Not consuming {path}: {e}")
            return None
        return cls(size=stat.st_size, mtime_ns=stat.st_mtime_ns, checksum=checksum)

    def matches(self, path: Path) -> bool:
        """
        True if path still holds the queued file.

        The content is only read if the size is the same but the mtime moved.
        A file which exists but can't be read is assumed unchanged.
        """
        try:
            stat = path.stat()
            if stat.st_size != self.size:
                return False
            if stat.st_mtime_ns == self.mtime_ns:
                return True
            return compute_checksum(path) == self.checksum
        except FileNotFoundError:
            return False
        except OSError as e:
            logger.debug(f"Could not read queued file {path}: {e}")
            return True


class StatSnapshot(NamedTuple):
    size: int
    mtime_ns: int


@dataclass(slots=True)
class Pending:
    """A file which is not queued yet, and what is known about its snapshot."""

    snapshot: StatSnapshot | None = None
    unchanged_since: float = 0.0
    mime_type: str = ""
    # None until the file has been unchanged for one tick
    consumable: bool | None = None
    warned: bool = False
    # Set after a failure to queue the file
    not_before: float = 0.0


class ConsumerState:
    """
    Decides which files in the consume folder are ready to be queued.

    Paths are reported with observe(), for any reason. Each tick() then judges
    the pending files by their stat, type and completeness. The caller passes
    in the time and publishes the files which are ready.
    """

    def __init__(
        self,
        name_filter: ConsumerFilter,
        *,
        walk_folders: bool,
        stability_delay: float,
    ) -> None:
        """
        Args:
            name_filter: Decides which paths are ignored by name.
            walk_folders: Whether an observed folder stands for the files in it.
            stability_delay: Seconds a file must remain unchanged if its format
                has no completeness check.
        """
        self.pending: dict[Path, Pending] = {}
        # Files handed to Celery, which stay on disk until they are consumed
        self.queued: dict[Path, QueuedFile] = {}
        self._name_filter = name_filter
        self._walk_folders = walk_folders
        self._stability_delay = stability_delay
        self._incomplete_ceiling = max(MIN_INCOMPLETE_CEILING, 2 * stability_delay)

    def observe(self, paths: Iterable[Path | str]) -> None:
        """Look at paths which appeared, changed or were deleted."""
        for path in map(Path, paths):
            if self._name_filter.is_ignored(path):
                continue
            resolved = path.resolve()

            fingerprint = self.queued.get(resolved)
            if fingerprint is not None:
                if fingerprint.matches(resolved):
                    # A stray event (NAS, AV scan, etc.), see GH #13511
                    logger.debug(f"Ignoring event for queued file: {resolved}")
                    continue
                # Consumed, or a new file reusing the name, see GH #14965
                del self.queued[resolved]

            if path.is_dir():
                # A folder moved here is reported without the files inside it
                if self._walk_folders:
                    self.observe(self._name_filter.walk(path, recursive=True))
            elif path.is_file():
                self.pending.setdefault(resolved, Pending())

    def tick(self, now: float) -> list[Path]:
        """
        Return the files which are ready to be queued.

        They stay pending until mark_queued() or mark_failed() is called.
        """
        ready: list[Path] = []
        for path, entry in list(self.pending.items()):
            try:
                if self._is_ready(path, entry, now):
                    ready.append(path)
            except Exception as e:
                # An unreadable file or a broken parser plugin
                if not entry.warned:
                    logger.warning(f"Unable to check {path}, will keep trying: {e}")
                    entry.warned = True
        return ready

    def mark_queued(self, path: Path, fingerprint: QueuedFile) -> None:
        """Record that path was handed to Celery."""
        self.pending.pop(path, None)
        self.queued[path] = fingerprint

    def mark_failed(self, path: Path, now: float) -> None:
        """Keep path pending, but don't return it again until RETRY_DELAY is over."""
        self.pending[path].not_before = now + RETRY_DELAY

    def _is_ready(self, path: Path, entry: Pending, now: float) -> bool:
        try:
            info = path.stat()
        except FileNotFoundError:
            logger.debug(f"No longer exists: {path}")
            del self.pending[path]
            return False

        snapshot = StatSnapshot(info.st_size, info.st_mtime_ns)
        if snapshot != entry.snapshot:
            entry.snapshot = snapshot
            entry.unchanged_since = now
            entry.consumable = None
            return False

        if now < entry.not_before:
            return False

        # Some scanners create an empty placeholder and write it much later
        if not snapshot.size:
            return False

        if entry.consumable is None:
            entry.mime_type = magic.from_file(path, mime=True)
            entry.consumable = is_consumable(entry.mime_type, path)
            if is_recoverable_pdf(entry.mime_type, path):
                entry.mime_type = "application/pdf"

        unchanged_for = now - entry.unchanged_since
        is_stable = unchanged_for >= self._stability_delay

        if not entry.consumable:
            # The type may still change while the file is being written. If it
            # does later on, the write brings the file back.
            if is_stable:
                logger.info(f"Ignoring {path}: unsupported type {entry.mime_type}")
                del self.pending[path]
            return False

        completeness = check_completeness(path, entry.mime_type)
        if completeness is Completeness.INCOMPLETE:
            if unchanged_for < self._incomplete_ceiling:
                return False
            logger.warning(
                f"{path} looks truncated, but has not changed for "
                f"{unchanged_for:.0f}s, consuming it anyway",
            )
            return True
        return completeness is Completeness.COMPLETE or is_stable
