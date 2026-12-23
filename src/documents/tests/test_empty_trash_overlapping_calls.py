import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest
from pytest_django.fixtures import Settings

from documents import tasks
from documents.media_lock import media_lock
from documents.models import Document
from paperless_testing.dirs import PaperlessDirs
from paperless_testing.factories import DocumentFactory
from paperless_testing.samples import SIMPLE_DIGITAL_PDF


def _trashed_document(dirs: PaperlessDirs, title: str) -> tuple[Document, Path]:
    # The title-only filename format keeps the generated filename equal to the
    # stored one, so creating the document does not move the file.
    doc = DocumentFactory(
        title=title,
        filename=f"{title}.pdf",
        mime_type="application/pdf",
    )
    original = dirs.originals_dir / f"{title}.pdf"
    shutil.copy(SIMPLE_DIGITAL_PDF, original)
    doc.delete()
    return doc, original


@pytest.mark.django_db
class TestEmptyTrashOverlappingCalls:
    def test_call_that_waits_for_the_lock_still_removes_its_files(
        self,
        paperless_dirs: PaperlessDirs,
        settings: Settings,
    ) -> None:
        """
        GIVEN:
            - Two trashed documents with files on disk
            - A second empty_trash call that runs to completion while the first
              is waiting for media.lock, as happens with two overlapping
              requests in one process
        WHEN:
            - The first call gets the lock and deletes its document
        THEN:
            - Both documents are gone from the database
            - Both documents' files are gone from disk, not just the files of
              the call that finished first
        """
        settings.FILENAME_FORMAT = "{{ title }}"
        first, first_original = _trashed_document(paperless_dirs, "first")
        second, second_original = _trashed_document(paperless_dirs, "second")
        assert first_original.is_file()
        assert second_original.is_file()
        interleaved = False

        @contextmanager
        def lock_after_other_call(*args, **kwargs) -> Iterator[None]:
            nonlocal interleaved
            if not interleaved:
                interleaved = True
                tasks.empty_trash(doc_ids=[second.pk])
            with media_lock(*args, **kwargs):
                yield

        with mock.patch("documents.tasks.media_lock", lock_after_other_call):
            tasks.empty_trash(doc_ids=[first.pk])

        assert not Document.global_objects.filter(pk__in=[first.pk, second.pk]).exists()
        assert not second_original.exists()
        assert not first_original.exists()
