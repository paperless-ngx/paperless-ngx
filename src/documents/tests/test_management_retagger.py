"""
Tests for the document_retagger management command.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from documents.file_moves import _active_collector
from documents.models import Correspondent
from documents.models import Document
from documents.models import DocumentType
from documents.models import MatchingModel
from documents.models import StoragePath
from documents.models import Tag
from paperless_testing.dirs import DirectoriesMixin
from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import DocumentTypeFactory
from paperless_testing.factories import StoragePathFactory
from paperless_testing.factories import TagFactory

if TYPE_CHECKING:
    from pytest_django.fixtures import Settings
    from pytest_mock import MockerFixture

    from paperless_testing.dirs import PaperlessDirs

# ---------------------------------------------------------------------------
# Module-level type aliases
# ---------------------------------------------------------------------------

StoragePathTuple = tuple[StoragePath, StoragePath, StoragePath]
TagTuple = tuple[Tag, Tag, Tag, Tag, Tag]
CorrespondentTuple = tuple[Correspondent, Correspondent]
DocumentTypeTuple = tuple[DocumentType, DocumentType]
DocumentTuple = tuple[Document, Document, Document, Document]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def storage_paths(db) -> StoragePathTuple:
    """Three storage paths with varying match rules."""
    sp1 = StoragePathFactory(
        path="{created_data}/{title}",
        match="auto document",
        matching_algorithm=MatchingModel.MATCH_LITERAL,
    )
    sp2 = StoragePathFactory(
        path="{title}",
        match="^first|^unrelated",
        matching_algorithm=MatchingModel.MATCH_REGEX,
    )
    sp3 = StoragePathFactory(
        path="{title}",
        match="^blah",
        matching_algorithm=MatchingModel.MATCH_REGEX,
    )
    return sp1, sp2, sp3


@pytest.fixture()
def tags(db) -> TagTuple:
    """Tags covering the common matching scenarios."""
    tag_first = TagFactory(match="first", matching_algorithm=Tag.MATCH_ANY)
    tag_second = TagFactory(match="second", matching_algorithm=Tag.MATCH_ANY)
    tag_inbox = TagFactory(is_inbox_tag=True)
    tag_no_match = TagFactory()
    tag_auto = TagFactory(matching_algorithm=Tag.MATCH_AUTO)
    return tag_first, tag_second, tag_inbox, tag_no_match, tag_auto


@pytest.fixture()
def correspondents(db) -> CorrespondentTuple:
    """Two correspondents matching 'first' and 'second' content."""
    c_first = CorrespondentFactory(
        match="first",
        matching_algorithm=MatchingModel.MATCH_ANY,
    )
    c_second = CorrespondentFactory(
        match="second",
        matching_algorithm=MatchingModel.MATCH_ANY,
    )
    return c_first, c_second


@pytest.fixture()
def document_types(db) -> DocumentTypeTuple:
    """Two document types matching 'first' and 'second' content."""
    dt_first = DocumentTypeFactory(
        match="first",
        matching_algorithm=MatchingModel.MATCH_ANY,
    )
    dt_second = DocumentTypeFactory(
        match="second",
        matching_algorithm=MatchingModel.MATCH_ANY,
    )
    return dt_first, dt_second


@pytest.fixture()
def documents(storage_paths: StoragePathTuple, tags: TagTuple) -> DocumentTuple:
    """Four documents with varied content used across most retagger tests."""
    _, _, sp3 = storage_paths
    _, _, tag_inbox, tag_no_match, tag_auto = tags

    d1 = DocumentFactory(checksum="A", title="A", content="first document")
    d2 = DocumentFactory(checksum="B", title="B", content="second document")
    d3 = DocumentFactory(
        checksum="C",
        title="C",
        content="unrelated document",
        storage_path=sp3,
    )
    d4 = DocumentFactory(checksum="D", title="D", content="auto document")

    d3.tags.add(tag_inbox, tag_no_match)
    d4.tags.add(tag_auto)

    return d1, d2, d3, d4


def _get_docs() -> DocumentTuple:
    return (
        Document.objects.get(title="A"),
        Document.objects.get(title="B"),
        Document.objects.get(title="C"),
        Document.objects.get(title="D"),
    )


# ---------------------------------------------------------------------------
# Tag assignment
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerTags(DirectoriesMixin):
    @pytest.mark.usefixtures("documents")
    def test_add_tags(self, tags: TagTuple) -> None:
        tag_first, tag_second, *_ = tags
        call_command("document_retagger", "--tags", skip_checks=True)
        d_first, d_second, d_unrelated, d_auto = _get_docs()

        assert d_first.tags.count() == 1
        assert d_second.tags.count() == 1
        assert d_unrelated.tags.count() == 2
        assert d_auto.tags.count() == 1
        assert d_first.tags.first() == tag_first
        assert d_second.tags.first() == tag_second

    def test_overwrite_removes_stale_tags_and_preserves_inbox(
        self,
        documents: DocumentTuple,
        tags: TagTuple,
    ) -> None:
        d1, *_ = documents
        tag_first, tag_second, tag_inbox, tag_no_match, _ = tags
        d1.tags.add(tag_second)

        call_command("document_retagger", "--tags", "--overwrite", skip_checks=True)

        d_first, d_second, d_unrelated, d_auto = _get_docs()

        assert Tag.objects.filter(id=tag_second.id).exists()
        assert list(d_first.tags.values_list("id", flat=True)) == [tag_first.id]
        assert list(d_second.tags.values_list("id", flat=True)) == [tag_second.id]
        assert set(d_unrelated.tags.values_list("id", flat=True)) == {
            tag_inbox.id,
            tag_no_match.id,
        }
        assert d_auto.tags.count() == 0

    @pytest.mark.usefixtures("documents")
    @pytest.mark.parametrize(
        "extra_args",
        [
            pytest.param([], id="no_base_url"),
            pytest.param(["--base-url=http://localhost"], id="with_base_url"),
        ],
    )
    def test_suggest_does_not_apply_tags(self, extra_args: list[str]) -> None:
        call_command(
            "document_retagger",
            "--tags",
            "--suggest",
            *extra_args,
            skip_checks=True,
        )
        d_first, d_second, _, d_auto = _get_docs()

        assert d_first.tags.count() == 0
        assert d_second.tags.count() == 0
        assert d_auto.tags.count() == 1


# ---------------------------------------------------------------------------
# Document type assignment
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerDocumentType(DirectoriesMixin):
    @pytest.mark.usefixtures("documents")
    def test_add_type(self, document_types: DocumentTypeTuple) -> None:
        dt_first, dt_second = document_types
        call_command("document_retagger", "--document_type", skip_checks=True)
        d_first, d_second, _, _ = _get_docs()

        assert d_first.document_type == dt_first
        assert d_second.document_type == dt_second

    @pytest.mark.usefixtures("documents", "document_types")
    @pytest.mark.parametrize(
        "extra_args",
        [
            pytest.param([], id="no_base_url"),
            pytest.param(["--base-url=http://localhost"], id="with_base_url"),
        ],
    )
    def test_suggest_does_not_apply_document_type(self, extra_args: list[str]) -> None:
        call_command(
            "document_retagger",
            "--document_type",
            "--suggest",
            *extra_args,
            skip_checks=True,
        )
        d_first, d_second, _, _ = _get_docs()

        assert d_first.document_type is None
        assert d_second.document_type is None

    @pytest.mark.parametrize(
        ("use_first_flag", "expects_assignment"),
        [
            pytest.param(["--use-first"], True, id="use_first_assigns_first_match"),
            pytest.param([], False, id="no_use_first_skips_ambiguous_match"),
        ],
    )
    def test_use_first_with_multiple_matches(
        self,
        use_first_flag: list[str],
        *,
        expects_assignment: bool,
    ) -> None:
        DocumentTypeFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        DocumentTypeFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        doc = DocumentFactory(content="ambiguous content")

        call_command(
            "document_retagger",
            "--document_type",
            *use_first_flag,
            skip_checks=True,
        )

        doc.refresh_from_db()
        assert (doc.document_type is not None) is expects_assignment


# ---------------------------------------------------------------------------
# Correspondent assignment
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerCorrespondent(DirectoriesMixin):
    @pytest.mark.usefixtures("documents")
    def test_add_correspondent(self, correspondents: CorrespondentTuple) -> None:
        c_first, c_second = correspondents
        call_command("document_retagger", "--correspondent", skip_checks=True)
        d_first, d_second, _, _ = _get_docs()

        assert d_first.correspondent == c_first
        assert d_second.correspondent == c_second

    @pytest.mark.usefixtures("documents", "correspondents")
    @pytest.mark.parametrize(
        "extra_args",
        [
            pytest.param([], id="no_base_url"),
            pytest.param(["--base-url=http://localhost"], id="with_base_url"),
        ],
    )
    def test_suggest_does_not_apply_correspondent(self, extra_args: list[str]) -> None:
        call_command(
            "document_retagger",
            "--correspondent",
            "--suggest",
            *extra_args,
            skip_checks=True,
        )
        d_first, d_second, _, _ = _get_docs()

        assert d_first.correspondent is None
        assert d_second.correspondent is None

    @pytest.mark.parametrize(
        ("use_first_flag", "expects_assignment"),
        [
            pytest.param(["--use-first"], True, id="use_first_assigns_first_match"),
            pytest.param([], False, id="no_use_first_skips_ambiguous_match"),
        ],
    )
    def test_use_first_with_multiple_matches(
        self,
        use_first_flag: list[str],
        *,
        expects_assignment: bool,
    ) -> None:
        CorrespondentFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        CorrespondentFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        doc = DocumentFactory(content="ambiguous content")

        call_command(
            "document_retagger",
            "--correspondent",
            *use_first_flag,
            skip_checks=True,
        )

        doc.refresh_from_db()
        assert (doc.correspondent is not None) is expects_assignment


# ---------------------------------------------------------------------------
# Storage path assignment
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerStoragePath(DirectoriesMixin):
    @pytest.mark.usefixtures("documents")
    def test_add_storage_path(self, storage_paths: StoragePathTuple) -> None:
        """
        GIVEN documents matching various storage path rules
        WHEN document_retagger --storage_path is called
        THEN matching documents get the correct path; existing path is unchanged
        """
        sp1, sp2, sp3 = storage_paths
        call_command("document_retagger", "--storage_path", skip_checks=True)
        d_first, d_second, d_unrelated, d_auto = _get_docs()

        assert d_first.storage_path == sp2
        assert d_auto.storage_path == sp1
        assert d_second.storage_path is None
        assert d_unrelated.storage_path == sp3

    @pytest.mark.usefixtures("documents")
    def test_overwrite_storage_path(self, storage_paths: StoragePathTuple) -> None:
        """
        GIVEN a document with an existing storage path that matches a different rule
        WHEN document_retagger --storage_path --overwrite is called
        THEN the existing path is replaced by the newly matched path
        """
        sp1, sp2, _ = storage_paths
        call_command(
            "document_retagger",
            "--storage_path",
            "--overwrite",
            skip_checks=True,
        )
        d_first, d_second, d_unrelated, d_auto = _get_docs()

        assert d_first.storage_path == sp2
        assert d_auto.storage_path == sp1
        assert d_second.storage_path is None
        assert d_unrelated.storage_path == sp2

    @pytest.mark.parametrize(
        ("use_first_flag", "expects_assignment"),
        [
            pytest.param(["--use-first"], True, id="use_first_assigns_first_match"),
            pytest.param([], False, id="no_use_first_skips_ambiguous_match"),
        ],
    )
    def test_use_first_with_multiple_matches(
        self,
        use_first_flag: list[str],
        *,
        expects_assignment: bool,
    ) -> None:
        StoragePathFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        StoragePathFactory(
            match="ambiguous",
            matching_algorithm=MatchingModel.MATCH_ANY,
        )
        doc = DocumentFactory(content="ambiguous content")

        call_command(
            "document_retagger",
            "--storage_path",
            *use_first_flag,
            skip_checks=True,
        )

        doc.refresh_from_db()
        assert (doc.storage_path is not None) is expects_assignment


# ---------------------------------------------------------------------------
# ID range filtering
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerIdRange(DirectoriesMixin):
    @pytest.mark.parametrize(
        "include_extra",
        [
            pytest.param(False, id="narrow_range_limits_scope"),
            pytest.param(True, id="wide_range_tags_all_matches"),
        ],
    )
    def test_id_range_limits_scope(
        self,
        tags: TagTuple,
        documents: DocumentTuple,
        *,
        include_extra: bool,
    ) -> None:
        first, second, *_ = documents
        extra = DocumentFactory(content="NOT the first document")
        upper_bound = extra if include_extra else second
        call_command(
            "document_retagger",
            "--tags",
            "--id-range",
            str(first.pk),
            str(upper_bound.pk),
            skip_checks=True,
        )
        tag_first, *_ = tags
        tagged = Document.objects.filter(tags=tag_first)
        assert set(tagged) == ({first, extra} if include_extra else {first})

    @pytest.mark.usefixtures("documents")
    @pytest.mark.parametrize(
        "args",
        [
            pytest.param(["--tags", "--id-range"], id="missing_both_values"),
            pytest.param(["--tags", "--id-range", "a", "b"], id="non_integer_values"),
        ],
    )
    def test_id_range_invalid_arguments_raise(self, args: list[str]) -> None:
        with pytest.raises((CommandError, SystemExit)):
            call_command("document_retagger", *args, skip_checks=True)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerEdgeCases(DirectoriesMixin):
    @pytest.mark.usefixtures("documents")
    def test_no_targets_exits_cleanly(self) -> None:
        """Calling the retagger with no classifier targets should not raise."""
        call_command("document_retagger", skip_checks=True)

    @pytest.mark.usefixtures("documents")
    def test_inbox_only_skips_non_inbox_documents(self) -> None:
        """--inbox-only must restrict processing to documents with an inbox tag."""
        call_command("document_retagger", "--tags", "--inbox-only", skip_checks=True)
        d_first, _, d_unrelated, _ = _get_docs()

        assert d_first.tags.count() == 0
        assert d_unrelated.tags.count() == 2


@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerFileMoves:
    def test_each_document_is_processed_in_its_own_scope(
        self,
        paperless_dirs: PaperlessDirs,
        settings: Settings,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - Two documents and a filename format using the correspondent
            - A classifier suggestion assigning a correspondent to each
        WHEN:
            - document_retagger runs with --correspondent
        THEN:
            - Each document is processed inside an open file move scope
            - When the second document is processed, the first one's file has
              already moved
            - Both files end at their final paths
        """
        settings.FILENAME_FORMAT = "{correspondent}/{title}"
        (paperless_dirs.originals_dir / "none").mkdir(exist_ok=True)
        for title in ("first", "second"):
            (paperless_dirs.originals_dir / "none" / f"{title}.pdf").write_bytes(b"x")
            DocumentFactory(
                title=title,
                filename=f"none/{title}.pdf",
                mime_type="application/pdf",
            )
        correspondent = CorrespondentFactory(name="acme")
        processed: list[Document] = []
        scope_open: list[bool] = []
        seen_first_moved: list[bool] = []

        def fake_set_correspondent(sender, document, **kwargs):
            scope_open.append(_active_collector.get() is not None)
            # Order-agnostic: on the second call, check the first one's file.
            if processed:
                first = processed[0]
                seen_first_moved.append(
                    (
                        paperless_dirs.originals_dir / "acme" / f"{first.title}.pdf"
                    ).is_file(),
                )
            processed.append(document)
            document.correspondent = correspondent
            document.save(update_fields=("correspondent",))
            return correspondent

        mocker.patch(
            "documents.management.commands.document_retagger.load_classifier",
        )
        mocker.patch(
            "documents.management.commands.document_retagger.set_correspondent",
            side_effect=fake_set_correspondent,
        )

        call_command("document_retagger", "--correspondent", skip_checks=True)

        assert scope_open == [True, True]
        assert seen_first_moved == [True]
        for title in ("first", "second"):
            assert (paperless_dirs.originals_dir / "acme" / f"{title}.pdf").is_file()
