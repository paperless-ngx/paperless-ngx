"""
Tests for the document consumer management command.

What decides whether a file is ready is tested in consume_folder/, these tests
cover queueing a file, the command's arguments and the watch loop around it.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from threading import Event
from threading import Thread
from time import monotonic
from time import sleep
from typing import TYPE_CHECKING

import pytest
from django import db
from django.core.management import CommandError
from django.db import DatabaseError

from documents.consume_folder import state
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentSource
from documents.management.commands import document_consumer
from documents.management.commands.document_consumer import Command
from documents.management.commands.document_consumer import _consume_file
from documents.management.commands.document_consumer import _tags_from_path
from documents.models import Tag
from paperless_testing.factories import TagFactory

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Generator
    from collections.abc import Iterator
    from pathlib import Path
    from unittest.mock import MagicMock

    from pytest_django.fixtures import Settings
    from pytest_mock import MockerFixture

PDF_CONTENT = b"%PDF-1.4\n%test\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"


@pytest.fixture
def consumption_dir(tmp_path: Path) -> Path:
    """Create a temporary consumption directory for testing."""
    consume_dir = tmp_path / "consume"
    consume_dir.mkdir()
    return consume_dir


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    """Create a sample PDF file."""
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(PDF_CONTENT)
    return pdf_path


@pytest.fixture
def mock_consume_file_delay(mocker: MockerFixture) -> MagicMock:
    """Mock the consume_file task."""
    return mocker.patch(
        "documents.management.commands.document_consumer.consume_file",
    )


def queued_documents(mock_task: MagicMock) -> list[ConsumableDocument]:
    """The documents handed to the task so far."""
    return [
        call.kwargs["kwargs"]["input_doc"]
        for call in mock_task.apply_async.call_args_list
    ]


def queued_names(mock_task: MagicMock) -> list[str]:
    """The names of the files handed to the task so far, in name order."""
    return sorted(doc.original_file.name for doc in queued_documents(mock_task))


class TestConsumeFile:
    """Tests for the _consume_file function."""

    def test_consume_queues_file(
        self,
        consumption_dir: Path,
        sample_pdf: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        """Test _consume_file queues a valid file."""
        target = consumption_dir / "document.pdf"
        shutil.copy(sample_pdf, target)

        result = _consume_file(
            filepath=target,
            consumption_dir=consumption_dir,
            subdirs_as_tags=False,
        )

        assert result is True
        mock_consume_file_delay.apply_async.assert_called_once()
        call_args = mock_consume_file_delay.apply_async.call_args
        consumable_doc = call_args.kwargs["kwargs"]["input_doc"]
        assert isinstance(consumable_doc, ConsumableDocument)
        assert consumable_doc.original_file == target
        assert consumable_doc.source == DocumentSource.ConsumeFolder

    def test_consume_nonexistent_file(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        """Test _consume_file handles nonexistent files gracefully."""
        result = _consume_file(
            filepath=consumption_dir / "nonexistent.pdf",
            consumption_dir=consumption_dir,
            subdirs_as_tags=False,
        )
        assert result is False
        mock_consume_file_delay.apply_async.assert_not_called()

    def test_consume_with_apply_async_failure(
        self,
        consumption_dir: Path,
        sample_pdf: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        """Test _consume_file reports failure when apply_async raises."""
        target = consumption_dir / "document.pdf"
        shutil.copy(sample_pdf, target)

        mock_consume_file_delay.apply_async.side_effect = Exception("broker down")

        result = _consume_file(
            filepath=target,
            consumption_dir=consumption_dir,
            subdirs_as_tags=False,
        )
        assert result is False

    def test_consume_with_tags_error(
        self,
        consumption_dir: Path,
        sample_pdf: Path,
        mock_consume_file_delay: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        """Test _consume_file handles errors during tag creation"""
        target = consumption_dir / "document.pdf"
        shutil.copy(sample_pdf, target)

        mocker.patch(
            "documents.management.commands.document_consumer._tags_from_path",
            side_effect=DatabaseError("Something happened"),
        )

        result = _consume_file(
            filepath=target,
            consumption_dir=consumption_dir,
            subdirs_as_tags=True,
        )
        assert result is True
        mock_consume_file_delay.apply_async.assert_called_once()
        call_args = mock_consume_file_delay.apply_async.call_args
        overrides = call_args.kwargs["kwargs"]["overrides"]
        assert overrides.tag_ids is None


@pytest.mark.django_db
class TestTagsFromPath:
    """Tests for the _tags_from_path function."""

    def test_creates_tags_from_subdirectories(self, consumption_dir: Path) -> None:
        """Test tags are created for each subdirectory."""
        subdir = consumption_dir / "Invoice" / "2024"
        subdir.mkdir(parents=True)
        target = subdir / "document.pdf"
        target.touch()

        tag_ids = _tags_from_path(target, consumption_dir)

        assert len(tag_ids) == 2
        assert Tag.objects.filter(name="Invoice").exists()
        assert Tag.objects.filter(name="2024").exists()

    def test_reuses_existing_tags(self, consumption_dir: Path) -> None:
        """Test existing tags are reused (case-insensitive)."""
        existing_tag = TagFactory.create(name="existing")

        subdir = consumption_dir / "EXISTING"
        subdir.mkdir(parents=True)
        target = subdir / "document.pdf"
        target.touch()

        tag_ids = _tags_from_path(target, consumption_dir)

        assert len(tag_ids) == 1
        assert existing_tag.pk in tag_ids
        assert Tag.objects.filter(name__iexact="existing").count() == 1

    def test_no_tags_for_root_file(self, consumption_dir: Path) -> None:
        """Test no tags created for files directly in consumption dir."""
        target = consumption_dir / "document.pdf"
        target.touch()

        tag_ids = _tags_from_path(target, consumption_dir)

        assert len(tag_ids) == 0


@pytest.mark.management
class TestCommandValidation:
    """Tests for command argument validation."""

    def test_raises_for_missing_consumption_dir(
        self,
        settings: Settings,
    ) -> None:
        """Test command raises error when directory is not provided."""
        settings.CONSUMPTION_DIR = None
        with pytest.raises(CommandError, match="not configured"):
            cmd = Command()
            cmd.handle(directory=None, oneshot=True)

    def test_raises_for_nonexistent_directory(self, tmp_path: Path) -> None:
        """Test command raises error for nonexistent directory."""
        nonexistent = tmp_path / "nonexistent"

        with pytest.raises(CommandError, match="does not exist"):
            cmd = Command()
            cmd.handle(directory=str(nonexistent), oneshot=True)

    def test_raises_for_file_instead_of_directory(self, sample_pdf: Path) -> None:
        """Test command raises error when path is a file, not directory."""
        with pytest.raises(CommandError, match="not a directory"):
            cmd = Command()
            cmd.handle(directory=str(sample_pdf), oneshot=True)


@pytest.fixture
def command_settings(
    tmp_path: Path,
    settings: Settings,
    mocker: MockerFixture,
) -> Settings:
    """Settings for running the whole command, with a short tick."""
    settings.SCRATCH_DIR = tmp_path / "scratch"
    settings.CONSUMER_RECURSIVE = False
    settings.CONSUMER_SUBDIRS_AS_TAGS = False
    settings.CONSUMER_POLLING_INTERVAL = 0
    settings.CONSUMER_STABILITY_DELAY = 0.1
    settings.CONSUMER_IGNORE_PATTERNS = []
    settings.CONSUMER_IGNORE_DIRS = []
    mocker.patch.object(Command, "tick_ms", 50)
    return settings


@pytest.mark.management
class TestCommandOneshot:
    """Tests for oneshot mode."""

    @pytest.fixture
    def run(
        self,
        consumption_dir: Path,
        command_settings: Settings,
    ) -> Callable[[], None]:
        # Oneshot doesn't wait for the delay
        command_settings.CONSUMER_STABILITY_DELAY = 1000
        return lambda: Command().handle(directory=str(consumption_dir), oneshot=True)

    @pytest.mark.parametrize("recursive", [True, False])
    def test_queues_finished_files(
        self,
        consumption_dir: Path,
        command_settings: Settings,
        mock_consume_file_delay: MagicMock,
        run: Callable[[], None],
        *,
        recursive: bool,
    ) -> None:
        command_settings.CONSUMER_RECURSIVE = recursive
        (consumption_dir / "a.pdf").write_bytes(PDF_CONTENT)
        (consumption_dir / "b.txt").write_text("No completeness check")
        (consumption_dir / "sub").mkdir()
        (consumption_dir / "sub" / "c.pdf").write_bytes(PDF_CONTENT)

        run()

        assert queued_names(mock_consume_file_delay) == [
            "a.pdf",
            "b.txt",
            *(["c.pdf"] if recursive else []),
        ]
        # Nothing is watching to queue a file again if its task stops
        assert all(
            doc.expected_checksum is None
            for doc in queued_documents(mock_consume_file_delay)
        )

    def test_leaves_unfinished_files(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
        mocker: MockerFixture,
        caplog: pytest.LogCaptureFixture,
        run: Callable[[], None],
    ) -> None:
        truncated = consumption_dir / "truncated.pdf"
        truncated.write_bytes(PDF_CONTENT[:-3])
        (consumption_dir / "empty.pdf").touch()
        growing = consumption_dir / "growing.txt"
        growing.write_text("First line")
        mocker.patch.object(
            document_consumer,
            "sleep",
            side_effect=lambda _: growing.write_text("First line, second line"),
        )

        run()

        mock_consume_file_delay.apply_async.assert_not_called()
        for name in ("truncated.pdf", "empty.pdf", "growing.txt"):
            assert f"{consumption_dir / name}" in caplog.text

    def test_skips_ignored_and_unsupported_files(
        self,
        consumption_dir: Path,
        command_settings: Settings,
        mock_consume_file_delay: MagicMock,
        run: Callable[[], None],
    ) -> None:
        command_settings.CONSUMER_RECURSIVE = True
        command_settings.CONSUMER_IGNORE_PATTERNS = ["^temp_"]
        command_settings.CONSUMER_IGNORE_DIRS = ["skip"]
        (consumption_dir / "a.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
        (consumption_dir / "temp_a.pdf").write_bytes(PDF_CONTENT)
        (consumption_dir / "skip").mkdir()
        (consumption_dir / "skip" / "a.pdf").write_bytes(PDF_CONTENT)

        run()

        mock_consume_file_delay.apply_async.assert_not_called()

    def test_empty_folder_does_not_wait(
        self,
        mocker: MockerFixture,
        run: Callable[[], None],
    ) -> None:
        mock_sleep = mocker.patch.object(document_consumer, "sleep")

        run()

        mock_sleep.assert_not_called()


def wait_for(condition: Callable[[], bool], timeout_s: float = 10.0) -> None:
    """Block until the condition holds, failing the test if it never does."""
    deadline = monotonic() + timeout_s
    while not condition():
        assert monotonic() < deadline, "Timed out waiting for the consumer"
        sleep(0.02)


# Time in which the running command would have queued a file it wrongly
# considers ready, many times over
SETTLE_S = 1.0


@pytest.fixture
def start_consumer(
    consumption_dir: Path,
    command_settings: Settings,
    mock_consume_file_delay: MagicMock,
) -> Generator[Callable[[], None], None, None]:
    """Run the command in a thread, and stop it after the test."""
    threads: list[Thread] = []
    errors: list[Exception] = []

    def _run() -> None:
        try:
            Command().handle(directory=str(consumption_dir), oneshot=False)
        except Exception as e:
            errors.append(e)
        finally:
            db.connections.close_all()

    def _start() -> None:
        thread = Thread(target=_run)
        threads.append(thread)
        thread.start()

    yield _start

    for thread in threads:
        deadline = monotonic() + 5.0
        while thread.is_alive() and monotonic() < deadline:
            # Repeated, the command clears the flag as it starts
            Command.stop_flag.set()
            thread.join(timeout=0.1)
        assert not thread.is_alive(), "Consumer did not stop"
    assert not errors


@pytest.mark.management
class TestCommandWatch:
    """Tests of the running command, with real file system events."""

    @pytest.fixture(params=[0, 0.1], ids=["native", "polling"])
    def _both_modes(
        self,
        request: pytest.FixtureRequest,
        command_settings: Settings,
    ) -> None:
        command_settings.CONSUMER_POLLING_INTERVAL = request.param

    @pytest.fixture
    def running(
        self,
        consumption_dir: Path,
        start_consumer: Callable[[], None],
        mock_consume_file_delay: MagicMock,
    ) -> None:
        """A consumer known to be watching, as it has queued started.pdf."""
        (consumption_dir / "started.pdf").write_bytes(PDF_CONTENT)
        start_consumer()
        wait_for(lambda: mock_consume_file_delay.apply_async.called)
        mock_consume_file_delay.apply_async.reset_mock()

    @pytest.mark.usefixtures("running")
    def test_new_file_is_queued_once(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        (consumption_dir / "a.pdf").write_bytes(PDF_CONTENT)

        wait_for(lambda: mock_consume_file_delay.apply_async.called)
        sleep(SETTLE_S)
        assert queued_names(mock_consume_file_delay) == ["a.pdf"]
        (document,) = queued_documents(mock_consume_file_delay)
        assert document.expected_checksum == hashlib.sha256(PDF_CONTENT).hexdigest()

    @pytest.mark.usefixtures("_both_modes")
    def test_folder_moved_in(
        self,
        tmp_path: Path,
        consumption_dir: Path,
        command_settings: Settings,
        request: pytest.FixtureRequest,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        command_settings.CONSUMER_RECURSIVE = True
        request.getfixturevalue("running")
        folder = tmp_path / "folder"
        folder.mkdir()
        names = ["a.pdf", "b.pdf", "c.pdf"]
        for name in names:
            (folder / name).write_bytes(PDF_CONTENT)

        shutil.move(folder, consumption_dir / "folder")

        wait_for(lambda: mock_consume_file_delay.apply_async.call_count >= 3)
        assert queued_names(mock_consume_file_delay) == names

    def test_leftover_file_is_not_checked_for_every_new_one(
        self,
        consumption_dir: Path,
        command_settings: Settings,
        request: pytest.FixtureRequest,
        mock_consume_file_delay: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """
        GIVEN:
            - An unsupported file which stays in a recursive consume folder
        WHEN:
            - Another file arrives, which polling also reports as a change to
              the folder they are in
        THEN:
            - The unsupported file is not looked at again
        """
        caplog.set_level(logging.INFO)
        command_settings.CONSUMER_POLLING_INTERVAL = 0.1
        command_settings.CONSUMER_RECURSIVE = True
        (consumption_dir / "a.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
        request.getfixturevalue("running")
        wait_for(lambda: "Ignoring" in caplog.text)
        # Polling compares modification times in whole seconds
        sleep(1.1)

        (consumption_dir / "b.pdf").write_bytes(PDF_CONTENT)

        wait_for(lambda: mock_consume_file_delay.apply_async.called)
        sleep(SETTLE_S)
        assert caplog.text.count("Ignoring") == 1

    def test_file_appearing_before_the_watcher_exists(
        self,
        consumption_dir: Path,
        start_consumer: Callable[[], None],
        mock_consume_file_delay: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - A file which lands after the command starts, but before the
              operating system reports events, so there is never one for it
        WHEN:
            - The watch loop runs
        THEN:
            - The file is queued
        """

        def fake_watch(*args, stop_event: Event, **kwargs) -> Iterator[set]:
            (consumption_dir / "a.pdf").write_bytes(PDF_CONTENT)
            while not stop_event.wait(0.02):
                yield set()

        mocker.patch.object(document_consumer, "watch", fake_watch)

        start_consumer()

        wait_for(lambda: mock_consume_file_delay.apply_async.called)

    @pytest.mark.usefixtures("running")
    def test_changing_ignored_file_does_not_block_others(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        def keep_writing() -> bool:
            with (consumption_dir / "download.part").open("ab") as f:
                f.write(b"more")
            return mock_consume_file_delay.apply_async.called

        keep_writing()
        (consumption_dir / "a.pdf").write_bytes(PDF_CONTENT)

        wait_for(keep_writing)

    @pytest.mark.usefixtures("running")
    def test_scanner_pausing_mid_file(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A scanner which writes the start of a PDF, then pauses for much
              longer than the stability delay
        WHEN:
            - The scanner writes the rest
        THEN:
            - The file is queued then, and not before
        """
        target = consumption_dir / "a.pdf"
        target.write_bytes(PDF_CONTENT[:15])
        sleep(SETTLE_S)
        mock_consume_file_delay.apply_async.assert_not_called()

        with target.open("ab") as f:
            f.write(PDF_CONTENT[15:])

        wait_for(lambda: mock_consume_file_delay.apply_async.called)

    @pytest.mark.usefixtures("running")
    def test_failed_publish_is_retried(
        self,
        consumption_dir: Path,
        mock_consume_file_delay: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(state, "RETRY_DELAY", 0.1)
        apply_async = mock_consume_file_delay.apply_async
        apply_async.side_effect = [ConnectionError, ConnectionError, None]

        (consumption_dir / "a.pdf").write_bytes(PDF_CONTENT)

        wait_for(lambda: apply_async.call_count >= 3)
        sleep(SETTLE_S)
        assert apply_async.call_count == 3

    def test_subdirs_as_tags(
        self,
        consumption_dir: Path,
        command_settings: Settings,
        start_consumer: Callable[[], None],
        mock_consume_file_delay: MagicMock,
        mocker: MockerFixture,
    ) -> None:
        command_settings.CONSUMER_RECURSIVE = True
        command_settings.CONSUMER_SUBDIRS_AS_TAGS = True
        # The thread would commit tags outside the test's transaction
        tags = mocker.patch.object(
            document_consumer,
            "_tags_from_path",
            return_value=[1, 2],
        )
        target = consumption_dir / "Invoices" / "a.pdf"
        target.parent.mkdir()
        target.write_bytes(PDF_CONTENT)

        start_consumer()

        apply_async = mock_consume_file_delay.apply_async
        wait_for(lambda: apply_async.called)
        tags.assert_called_once_with(target, consumption_dir)
        assert apply_async.call_args.kwargs["kwargs"]["overrides"].tag_ids == [1, 2]
