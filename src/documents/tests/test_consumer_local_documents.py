import shutil
from pathlib import Path

import pytest
from pytest_django.fixtures import Settings

from documents.models import Document
from documents.tests.utils import GetConsumerMixin
from paperless_testing.dirs import DirectoriesMixin

SAMPLES = Path(__file__).parents[2] / "paperless/tests/samples"


@pytest.mark.django_db
class TestLocalDocuments(DirectoriesMixin, GetConsumerMixin):
    @pytest.mark.parametrize("name", ["mail/html.eml", "office/sample.docx"])
    def test_consume_local(self, name: str, settings: Settings, tmp_path: Path) -> None:
        settings.ARCHIVE_FILE_GENERATION = "never"
        source = SAMPLES / name
        copy = tmp_path / source.name
        shutil.copyfile(source, copy)
        with self.get_consumer(copy) as consumer:
            consumer.run()
        document = Document.objects.get()
        assert document.source_path.read_bytes() == source.read_bytes()
        assert document.archive_path is not None
        assert document.archive_path.read_bytes().startswith(b"%PDF")
        assert document.thumbnail_path.is_file()
        assert document.page_count
        assert document.content
