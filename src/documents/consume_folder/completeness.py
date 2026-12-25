"""
Checks which tell whether a file is still being written, from its content.
"""

from __future__ import annotations

import enum
import os
import re
from typing import TYPE_CHECKING
from typing import Final

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_PDF_HEADER_SIZE: Final[int] = 2048
_PDF_TAIL_SIZE: Final[int] = 1024
_PDF_PADDING: Final[bytes] = b"\x00 \t\r\n\f"
# [^<>]* keeps the match inside one dictionary, /L is a common key elsewhere
_PDF_LINEARIZED_LENGTH: Final = re.compile(rb"/Linearized[^<>]*/L\s+(\d+)")
# Anchored, or an earlier startxref in the tail could be the one validated
_PDF_STARTXREF: Final = re.compile(rb"startxref\s+(\d+)\s+%%EOF$")

_PNG_END: Final[bytes] = b"\x00\x00\x00\x00IEND\xaeB\x60\x82"


class Completeness(enum.Enum):
    COMPLETE = enum.auto()
    # Only ever returned on positive evidence the file is truncated
    INCOMPLETE = enum.auto()
    # No check exists for the format
    UNKNOWN = enum.auto()


def _read_tail(path: Path, size: int) -> tuple[bytes, int]:
    """Return up to the last size bytes of the file, and its total length."""
    with path.open("rb") as f:
        length = f.seek(0, os.SEEK_END)
        f.seek(max(0, length - size))
        return f.read(size), length


def _is_pdf_complete(path: Path) -> bool:
    tail, length = _read_tail(path, _PDF_TAIL_SIZE)
    tail = tail.rstrip(_PDF_PADDING)
    if not tail.endswith(b"%%EOF"):
        return False

    startxref = _PDF_STARTXREF.search(tail)
    if startxref and not 0 < int(startxref[1]) < length:
        return False

    # A linearized file has an %%EOF near its start, but also states its length
    with path.open("rb") as f:
        linearized = _PDF_LINEARIZED_LENGTH.search(f.read(_PDF_HEADER_SIZE))
    return not linearized or length >= int(linearized[1])


def _is_png_complete(path: Path) -> bool:
    tail, _ = _read_tail(path, len(_PNG_END))
    return tail == _PNG_END


_CHECKS: Final[dict[str, Callable[[Path], bool]]] = {
    "application/pdf": _is_pdf_complete,
    "image/png": _is_png_complete,
}


def check_completeness(path: Path, mime: str) -> Completeness:
    """
    Decide whether the file at path has been written completely.

    Reads only the start and end of the file. Raises OSError if it can't.
    """
    is_complete = _CHECKS.get(mime)
    if is_complete is None:
        return Completeness.UNKNOWN
    return Completeness.COMPLETE if is_complete(path) else Completeness.INCOMPLETE
