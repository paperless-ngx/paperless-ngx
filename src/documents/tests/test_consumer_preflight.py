from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from documents import consumer
from documents.consumer import ConsumerPreflightPlugin
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentMetadataOverrides
from documents.data_models import DocumentSource
from documents.plugins.base import StopConsumeTaskError
from documents.utils import compute_checksum
from paperless_testing.factories import DocumentFactory
from paperless_testing.fakes.progress import FakeProgressManager

if TYPE_CHECKING:
    from pathlib import Path

    from pytest_django.fixtures import Settings
    from pytest_mock import MockerFixture

    from paperless_testing.dirs import PaperlessDirs


@pytest.mark.django_db
class TestPreflightExpectedChecksum:
    """
    A consume folder file can change between being queued and being consumed.
    The watcher queues it again, so the first task has to leave it alone.
    """

    @pytest.fixture
    def original(self, tmp_path: Path) -> Path:
        path = tmp_path / "scan.txt"
        path.write_text("queued content")
        return path

    @pytest.fixture
    def progress(self) -> FakeProgressManager:
        return FakeProgressManager("scan.txt", "task-id")

    @pytest.fixture
    def plugin(
        self,
        paperless_dirs: PaperlessDirs,
        original: Path,
        progress: FakeProgressManager,
    ) -> ConsumerPreflightPlugin:
        return ConsumerPreflightPlugin(
            ConsumableDocument(
                DocumentSource.ConsumeFolder,
                original_file=original,
                expected_checksum=compute_checksum(original),
            ),
            DocumentMetadataOverrides(),
            progress,
            paperless_dirs.scratch_dir,
            "task-id",
        )

    def test_changed_file_is_left_alone(
        self,
        plugin: ConsumerPreflightPlugin,
        original: Path,
        progress: FakeProgressManager,
        settings: Settings,
    ) -> None:
        """
        GIVEN:
            - A file which was replaced after it was queued
            - Duplicates are deleted, and the new content is one
        WHEN:
            - The task for the first file starts
        THEN:
            - The task stops, with no progress shown, as that would never end
            - The new file is still there
        """
        settings.CONSUMER_DELETE_DUPLICATES = True
        original.write_text("new content")
        DocumentFactory.create(checksum=compute_checksum(original))

        with pytest.raises(StopConsumeTaskError):
            plugin.run()

        assert progress.payloads == []
        assert original.read_text() == "new content"

    def test_missing_file(
        self,
        plugin: ConsumerPreflightPlugin,
        original: Path,
        progress: FakeProgressManager,
    ) -> None:
        original.unlink()

        with pytest.raises(StopConsumeTaskError):
            plugin.run()

        assert progress.payloads == []

    def test_touched_file_is_consumed(
        self,
        plugin: ConsumerPreflightPlugin,
        original: Path,
        progress: FakeProgressManager,
        mocker: MockerFixture,
    ) -> None:
        """The file is only read once, even though two checks need its checksum."""
        os.utime(original, (1, 1))
        checksum = mocker.spy(consumer, "compute_checksum")

        plugin.run()

        assert len(progress.payloads) == 1
        checksum.assert_called_once()
