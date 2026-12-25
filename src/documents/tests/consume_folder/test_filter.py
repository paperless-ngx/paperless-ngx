from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from documents.consume_folder.filter import ConsumerFilter

if TYPE_CHECKING:
    from pathlib import Path


class TestIsIgnored:
    @pytest.mark.parametrize(
        "name",
        [
            ".scan.pdf",
            "desktop.ini",
            "Thumbs.db",
            "~$letter.docx",
            "scan.pdf.PART",
            "@eaDir/scan.pdf",
            "sub/__MACOSX/scan.pdf",
        ],
    )
    def test_ignored_by_default(self, tmp_path: Path, name: str) -> None:
        assert ConsumerFilter(tmp_path).is_ignored(tmp_path / name)

    def test_only_names_below_the_consume_folder_count(self, tmp_path: Path) -> None:
        directory = tmp_path / ".local" / "consume"

        assert not ConsumerFilter(directory).is_ignored(directory / "template.pdf")

    def test_user_pattern_applies_to_folders(self, tmp_path: Path) -> None:
        name_filter = ConsumerFilter(tmp_path, ignore_patterns=["^temp_"])

        assert name_filter.is_ignored(tmp_path / "temp_x" / "scan.pdf")

    def test_user_dir(self, tmp_path: Path) -> None:
        name_filter = ConsumerFilter(tmp_path, ignore_dirs=["skip"])

        assert name_filter.is_ignored(tmp_path / "sub" / "skip" / "scan.pdf")


class TestWalk:
    def test_skips_ignored_files(self, tmp_path: Path) -> None:
        folder = tmp_path / "sub"
        folder.mkdir()
        for path in (tmp_path / "a.pdf", tmp_path / "a.pdf.tmp", folder / "b.pdf"):
            path.write_bytes(b"content")

        found = ConsumerFilter(tmp_path).walk(tmp_path, recursive=True)

        assert set(found) == {tmp_path / "a.pdf", folder / "b.pdf"}
