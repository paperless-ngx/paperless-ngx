"""Tests for removing NUL characters from parsed text before it is stored."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from documents import tasks
from documents.consumer import ConsumerPlugin
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentMetadataOverrides
from documents.data_models import DocumentSource
from documents.models import Document
from paperless_testing.factories import DocumentFactory
from paperless_testing.fakes.progress import FakeProgressManager

if TYPE_CHECKING:
    from paperless_testing.dirs import PaperlessDirs

TEXT_WITH_NUL = b"Hello\n\nRegards\x00"


@pytest.mark.django_db
class TestNulContent:
    def test_consume_removes_nul_characters(
        self,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A text file containing a NUL character
        WHEN:
            - The file is consumed
        THEN:
            - The stored content has the NUL removed, since PostgreSQL text
              fields cannot hold it
        """
        source = paperless_dirs.scratch_dir / "nul.txt"
        source.write_bytes(TEXT_WITH_NUL)
        plugin = ConsumerPlugin(
            ConsumableDocument(DocumentSource.ApiUpload, original_file=source),
            DocumentMetadataOverrides(),
            FakeProgressManager(source.name, None),
            paperless_dirs.scratch_dir,
            "task-id",
        )
        plugin.setup()
        try:
            result = plugin.run()
        finally:
            plugin.cleanup()

        document = Document.objects.get(pk=result["document_id"])
        assert document.content == "Hello\n\nRegards"

    def test_reprocess_removes_nul_characters(
        self,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A stored text document whose file contains a NUL character
        WHEN:
            - The document is reprocessed
        THEN:
            - The stored content is replaced, with the NUL removed
        """
        original = paperless_dirs.originals_dir / "nul.txt"
        original.write_bytes(TEXT_WITH_NUL)
        document = DocumentFactory(filename="nul.txt", mime_type="text/plain")

        tasks.update_document_content_maybe_archive_file(document.pk)

        document.refresh_from_db()
        assert document.content == "Hello\n\nRegards"
