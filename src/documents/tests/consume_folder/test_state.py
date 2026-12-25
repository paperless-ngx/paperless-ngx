from __future__ import annotations

import logging
import os
import shutil
from typing import TYPE_CHECKING

import pytest

from documents.consume_folder import state
from documents.consume_folder.completeness import Completeness
from documents.consume_folder.filter import ConsumerFilter
from documents.consume_folder.state import ConsumerState
from documents.consume_folder.state import QueuedFile

if TYPE_CHECKING:
    from pathlib import Path

    from pytest_mock import MockerFixture

DELAY = 5.0


class Harness:
    """A ConsumerState whose opinion of each file is set by the test."""

    def __init__(
        self,
        directory: Path,
        mocker: MockerFixture,
        *,
        stability_delay: float = DELAY,
    ) -> None:
        self.directory = directory
        self.detect_mime = mocker.patch.object(
            state.magic,
            "from_file",
            return_value="application/pdf",
        )
        self.is_consumable = mocker.patch.object(
            state,
            "is_consumable",
            return_value=True,
        )
        self.check_completeness = mocker.patch.object(
            state,
            "check_completeness",
            return_value=Completeness.COMPLETE,
        )
        self.state = ConsumerState(
            ConsumerFilter(directory),
            walk_folders=True,
            stability_delay=stability_delay,
        )

    def add(self, name: str = "scan.pdf", content: bytes = b"content") -> Path:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.state.observe([path])
        return path

    def queue(self, path: Path) -> None:
        fingerprint = QueuedFile.capture(path)
        assert fingerprint is not None
        self.state.mark_queued(path, fingerprint)


@pytest.fixture
def consume_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "consume"
    directory.mkdir()
    return directory


@pytest.fixture
def harness(consume_dir: Path, mocker: MockerFixture) -> Harness:
    return Harness(consume_dir, mocker)


class TestTick:
    def test_complete_file_is_ready_once_unchanged(self, harness: Harness) -> None:
        path = harness.add()

        assert harness.state.tick(0) == []
        harness.detect_mime.assert_not_called()
        assert harness.state.tick(0.01) == [path]

    def test_unknown_format_waits_for_the_stability_delay(
        self,
        harness: Harness,
    ) -> None:
        harness.check_completeness.return_value = Completeness.UNKNOWN
        path = harness.add()

        assert harness.state.tick(0) == []
        assert harness.state.tick(4.9) == []
        # Written in place, as in a file preallocated at its final size
        path.write_bytes(b"CONTENT")
        os.utime(path, (1, 1))
        assert harness.state.tick(5.0) == []
        assert harness.state.tick(9.9) == []
        assert harness.state.tick(10.0) == [path]

    @pytest.mark.parametrize(
        ("stability_delay", "ceiling"),
        [(DELAY, 300), (200, 400)],
    )
    def test_truncated_file_is_held_until_the_ceiling(
        self,
        consume_dir: Path,
        caplog: pytest.LogCaptureFixture,
        mocker: MockerFixture,
        stability_delay: float,
        ceiling: float,
    ) -> None:
        harness = Harness(consume_dir, mocker, stability_delay=stability_delay)
        harness.check_completeness.return_value = Completeness.INCOMPLETE
        path = harness.add()

        assert harness.state.tick(0) == []
        assert harness.state.tick(ceiling - 1) == []
        assert not caplog.records
        assert harness.state.tick(ceiling) == [path]
        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    def test_empty_file_waits_for_content(self, harness: Harness) -> None:
        path = harness.add(content=b"")

        assert harness.state.tick(0) == []
        assert harness.state.tick(10_000) == []
        path.write_bytes(b"content")
        assert harness.state.tick(10_001) == []
        assert harness.state.tick(10_002) == [path]

    def test_missing_file_is_dropped(self, harness: Harness) -> None:
        path = harness.add()
        harness.state.tick(0)
        path.unlink()

        assert harness.state.tick(1) == []
        assert not harness.state.pending

    def test_unsupported_file_is_dropped_until_it_changes(
        self,
        harness: Harness,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """
        GIVEN:
            - A preallocated file, whose type is unknown until it is written
        WHEN:
            - It stays unsupported for the stability delay
            - It is written afterwards
        THEN:
            - It is dropped with one log message
            - It is ready once the content is supported
        """
        caplog.set_level(logging.INFO)
        harness.is_consumable.return_value = False
        path = harness.add(content=b"\x00" * 10)

        harness.state.tick(0)
        assert harness.state.tick(4.9) == []
        assert path in harness.state.pending
        assert harness.state.tick(5.0) == []
        assert path not in harness.state.pending
        assert [r.levelno for r in caplog.records] == [logging.INFO]

        harness.is_consumable.return_value = True
        harness.add(content=b"content")
        assert harness.state.tick(6) == []
        assert harness.state.tick(7) == [path]

    def test_recoverable_pdf_is_checked_as_pdf(self, harness: Harness) -> None:
        harness.detect_mime.return_value = "application/octet-stream"
        path = harness.add()

        harness.state.tick(0)
        harness.state.tick(1)

        harness.is_consumable.assert_called_with("application/octet-stream", path)
        harness.check_completeness.assert_called_with(path, "application/pdf")

    def test_type_is_detected_once_per_change(self, harness: Harness) -> None:
        harness.check_completeness.return_value = Completeness.INCOMPLETE
        path = harness.add()

        for now in range(10):
            harness.state.tick(now)
        assert harness.detect_mime.call_count == 1
        assert harness.is_consumable.call_count == 1

        path.write_bytes(b"content, and some more")
        for now in range(10, 20):
            harness.state.tick(now)
        assert harness.detect_mime.call_count == 2
        assert harness.is_consumable.call_count == 2

    def test_failing_check_keeps_the_file(
        self,
        harness: Harness,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        harness.is_consumable.side_effect = RuntimeError("broken plugin")
        path = harness.add()

        for now in range(10):
            assert harness.state.tick(now) == []
        assert [r.levelno for r in caplog.records] == [logging.WARNING]

        harness.is_consumable.side_effect = None
        assert harness.state.tick(10) == [path]


class TestObserve:
    def test_stray_event_for_queued_file(self, harness: Harness) -> None:
        path = harness.add()
        harness.queue(path)

        harness.state.observe([path])
        os.utime(path, (1, 1))
        harness.state.observe([path])

        assert not harness.state.pending

    def test_unreadable_queued_file_is_assumed_unchanged(
        self,
        harness: Harness,
        mocker: MockerFixture,
    ) -> None:
        path = harness.add()
        harness.queue(path)
        os.utime(path, (1, 1))
        mocker.patch(
            "documents.consume_folder.state.compute_checksum",
            side_effect=PermissionError("denied"),
        )

        harness.state.observe([path])

        assert not harness.state.pending

    def test_new_file_reusing_queued_name(self, harness: Harness) -> None:
        path = harness.add()
        harness.queue(path)

        harness.add(content=b"another")

        assert path in harness.state.pending
        assert not harness.state.queued

    def test_same_file_returning_after_consumption(self, harness: Harness) -> None:
        path = harness.add()
        harness.queue(path)
        path.unlink()
        harness.state.observe([path])

        harness.add()

        assert path in harness.state.pending

    def test_pending_file_keeps_its_age(self, harness: Harness) -> None:
        harness.check_completeness.return_value = Completeness.UNKNOWN
        path = harness.add()
        harness.state.tick(0)

        harness.state.observe([path])

        assert harness.state.tick(DELAY) == [path]

    def test_temporary_name(self, harness: Harness) -> None:
        temporary = harness.add("scan.pdf.tmp")
        final = temporary.with_suffix("")
        shutil.move(temporary, final)

        harness.state.observe([temporary, final])

        assert set(harness.state.pending) == {final}

    def test_symlink_out_of_the_folder(self, harness: Harness, tmp_path: Path) -> None:
        target = tmp_path / "elsewhere.pdf"
        target.write_bytes(b"content")
        link = harness.directory / "scan.pdf"
        link.symlink_to(target)

        harness.state.observe([link])

        assert set(harness.state.pending) == {target}


class TestPublishing:
    def test_failed_publish_is_retried_after_a_delay(self, harness: Harness) -> None:
        path = harness.add()
        harness.state.tick(0)
        assert harness.state.tick(1) == [path]

        harness.state.mark_failed(path, 1)

        assert harness.state.tick(2) == []
        assert harness.state.tick(60.9) == []
        assert harness.state.tick(61) == [path]
