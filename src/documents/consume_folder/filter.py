"""
Name based rules for which files in the consume folder are considered at all.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Final

if TYPE_CHECKING:
    from collections.abc import Iterable
    from collections.abc import Iterator


class ConsumerFilter:
    """
    Decides from its name alone whether a path in the consume folder is ignored.

    Whether the content is supported is decided later, since a file may still
    be empty or partial when it is first seen.
    """

    # Regular expressions searched for in the name of each file and folder
    DEFAULT_IGNORE_PATTERNS: Final[tuple[str, ...]] = (
        r"^\.",  # Hidden files, including the temporary files of rsync
        r"^desktop\.ini$",
        r"^Thumbs\.db$",
        r"^~\$",  # Office lock files
        # Written under a temporary name, then renamed
        r"(?i)\.(tmp|temp|part|partial|filepart|crdownload|download)$",
    )

    # Folder names, ignored along with everything inside them
    DEFAULT_IGNORE_DIRS: Final[tuple[str, ...]] = (
        "@eaDir",  # Synology NAS
        "__MACOSX",  # macOS archive artifacts
    )

    def __init__(
        self,
        directory: Path,
        *,
        ignore_patterns: Iterable[str] = (),
        ignore_dirs: Iterable[str] = (),
    ) -> None:
        """
        Args:
            directory: The consume folder. Its own path is never matched.
            ignore_patterns: Regular expressions to add to the defaults.
            ignore_dirs: Folder names to add to the defaults.
        """
        self._directory = directory
        self._patterns = [
            re.compile(p) for p in (*self.DEFAULT_IGNORE_PATTERNS, *ignore_patterns)
        ]
        self._ignore_dirs = {*self.DEFAULT_IGNORE_DIRS, *ignore_dirs}

    def is_ignored(self, path: Path) -> bool:
        """
        True if the name of path, or of a folder it is in, is ignored.

        The path must be inside the consume folder, so not a resolved symlink.
        """
        parts = path.relative_to(self._directory).parts
        return not self._ignore_dirs.isdisjoint(parts) or any(
            p.search(part) for part in parts for p in self._patterns
        )

    def walk(self, root: Path, *, recursive: bool) -> Iterator[Path]:
        """Yield the files in root which are not ignored, skipping ignored folders."""
        for parent, dirnames, filenames in os.walk(root):
            folder = Path(parent)
            for name in filenames:
                path = folder / name
                if not self.is_ignored(path) and path.is_file():
                    yield path
            dirnames[:] = [
                name
                for name in dirnames
                if recursive and not self.is_ignored(folder / name)
            ]
