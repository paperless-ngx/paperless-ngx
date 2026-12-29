import hashlib
import json
import shutil
import tempfile
from datetime import date
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock
from zipfile import ZIP_DEFLATED
from zipfile import ZIP_LZMA
from zipfile import ZipFile

import pytest
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.models import SocialApp
from allauth.socialaccount.models import SocialToken
from django.conf import settings
from django.contrib.auth.models import Group
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.test import TestCase
from django.test import override_settings
from django.utils import timezone
from guardian.models import GroupObjectPermission
from guardian.models import UserObjectPermission

from documents.management.commands import document_exporter
from documents.models import Correspondent
from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import DocumentBarcode
from documents.models import DocumentType
from documents.models import Note
from documents.models import OcrTemplate
from documents.models import OcrTemplateTarget
from documents.models import ShareLink
from documents.models import ShareLinkBundle
from documents.models import StoragePath
from documents.models import Tag
from documents.models import User
from documents.models import Workflow
from documents.models import WorkflowAction
from documents.models import WorkflowTrigger
from documents.sanity_checker import check_sanity
from documents.settings import EXPORTER_ARCHIVE_NAME
from documents.settings import EXPORTER_FILE_NAME
from documents.settings import EXPORTER_SHARE_LINK_BUNDLE_NAME
from documents.settings import EXPORTER_THUMBNAIL_NAME
from documents.tests.utils import SampleDirMixin
from paperless.models import ApplicationConfiguration
from paperless_mail.models import MailAccount
from paperless_testing.assertions import FileSystemAssertsMixin
from paperless_testing.dirs import DirectoriesMixin
from paperless_testing.dirs import PaperlessDirs
from paperless_testing.dirs import paperless_environment
from paperless_testing.factories import DocumentBarcodeFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import OcrTemplateFactory
from paperless_testing.factories import OcrTemplateTargetFactory
from paperless_testing.factories import OcrTemplateZoneFactory
from paperless_testing.permissions import grant_object
from paperless_testing.samples import install_document_samples


@pytest.mark.management
class TestExportImport(
    DirectoriesMixin,
    FileSystemAssertsMixin,
    SampleDirMixin,
    TestCase,
):
    def setUp(self) -> None:
        self.target = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.target)

        self.user = User.objects.create(username="temp_admin")
        self.user2 = User.objects.create(username="user2")
        self.group1 = Group.objects.create(name="group1")

        self.d1 = Document.objects.create(
            content="Content",
            checksum="1093cf6e32adbd16b06969df09215d42c4a3a8938cc18b39455953f08d1ff2ab",
            archive_checksum="706124ecde3c31616992fa979caed17a726b1c9ccdba70e82a4ff796cea97ccf",
            title="wow1",
            filename="0000001.pdf",
            mime_type="application/pdf",
            archive_filename="0000001.pdf",
        )
        self.d2 = Document.objects.create(
            content="Content",
            checksum="550d1bae0f746d4f7c6be07054eb20cc2f11988a58ef64ceae45e98f85e92a5b",
            title="wow2",
            filename="0000002.pdf",
            mime_type="application/pdf",
        )
        self.d3 = Document.objects.create(
            content="Content",
            checksum="f1ba6b7ff8548214a75adec228f5468a14fe187f445bc0b9485cbf1c35b15915",
            title="wow2",
            filename="0000003.pdf",
            mime_type="application/pdf",
        )
        self.d4 = Document.objects.create(
            content="Content",
            checksum="a81b16b6b313cfd7e60eb7b12598d1343b58622b4030cfa19a2724a02e98db1b",
            title="wow_dec",
            filename="0000004.pdf",
            mime_type="application/pdf",
        )

        self.note = Note.objects.create(
            note="This is a note. amaze.",
            document=self.d1,
            user=self.user,
        )

        grant_object(self.user2, self.d2, "view_document")
        grant_object(self.group1, self.d3, "view_document")

        self.t1 = Tag.objects.create(name="t")
        self.dt1 = DocumentType.objects.create(name="dt")
        self.c1 = Correspondent.objects.create(name="c")
        self.sp1 = StoragePath.objects.create(path="{created_year}-{title}")
        self.cf1 = CustomField.objects.create(
            name="Custom Field 1",
            data_type=CustomField.FieldDataType.STRING,
        )
        self.cfi1 = CustomFieldInstance.objects.create(
            field=self.cf1,
            value_text="cf instance 1",
            document=self.d1,
        )

        self.d1.tags.add(self.t1)
        self.d1.correspondent = self.c1
        self.d1.document_type = self.dt1
        self.d1.save()
        self.d4.storage_path = self.sp1
        self.d4.save()

        self.trigger = WorkflowTrigger.objects.create(
            type=WorkflowTrigger.WorkflowTriggerType.CONSUMPTION,
            sources=[str(WorkflowTrigger.DocumentSourceChoices.CONSUME_FOLDER.value)],
            filter_filename="*",
        )
        self.action = WorkflowAction.objects.create(assign_title="new title")
        self.workflow = Workflow.objects.create(name="Workflow 1", order="0")
        self.workflow.triggers.add(self.trigger)
        self.workflow.actions.add(self.action)
        self.workflow.save()

        super().setUp()

    def _get_document_from_manifest(self, manifest, id):
        f = list(
            filter(
                lambda d: d["model"] == "documents.document" and d["pk"] == id,
                manifest,
            ),
        )
        if len(f) == 1:
            return f[0]
        else:
            raise ValueError(f"document with id {id} does not exist in manifest")

    def _do_export(
        self,
        *,
        use_filename_format=False,
        compare_checksums=False,
        compare_json=False,
        delete=False,
        no_archive=False,
        no_thumbnail=False,
        split_manifest=False,
        use_folder_prefix=False,
        data_only=False,
    ):
        args = ["document_exporter", self.target]
        if use_filename_format:
            args += ["--use-filename-format"]
        if compare_checksums:
            args += ["--compare-checksums"]
        if compare_json:
            args += ["--compare-json"]
        if delete:
            args += ["--delete"]
        if no_archive:
            args += ["--no-archive"]
        if no_thumbnail:
            args += ["--no-thumbnail"]
        if split_manifest:
            args += ["--split-manifest"]
        if use_folder_prefix:
            args += ["--use-folder-prefix"]
        if data_only:
            args += ["--data-only"]

        call_command(*args, skip_checks=True)

        with (self.target / "manifest.json").open() as f:
            manifest = json.load(f)

        return manifest

    def test_exporter(self, *, use_filename_format=False) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        num_permission_objects = Permission.objects.count()

        manifest = self._do_export(use_filename_format=use_filename_format)

        # dont include consumer or AnonymousUser users
        self.assertEqual(
            len(list(filter(lambda e: e["model"] == "auth.user", manifest))),
            2,
        )

        self.assertEqual(
            len(list(filter(lambda e: e["model"] == "documents.document", manifest))),
            4,
        )

        self.assertIsFile(self.target / "manifest.json")

        self.assertEqual(
            self._get_document_from_manifest(manifest, self.d1.id)["fields"]["title"],
            "wow1",
        )
        self.assertEqual(
            self._get_document_from_manifest(manifest, self.d2.id)["fields"]["title"],
            "wow2",
        )
        self.assertEqual(
            self._get_document_from_manifest(manifest, self.d3.id)["fields"]["title"],
            "wow2",
        )
        self.assertEqual(
            self._get_document_from_manifest(manifest, self.d4.id)["fields"]["title"],
            "wow_dec",
        )

        for element in manifest:
            if element["model"] == "documents.document":
                fname = str(
                    self.target / element[document_exporter.EXPORTER_FILE_NAME],
                )
                self.assertIsFile(fname)
                self.assertIsFile(
                    self.target / element[document_exporter.EXPORTER_THUMBNAIL_NAME],
                )

                with Path(fname).open("rb") as f:
                    checksum = hashlib.sha256(f.read()).hexdigest()
                self.assertEqual(checksum, element["fields"]["checksum"])

                # Generated field "content_length" should not be exported,
                # it is automatically computed during import.
                self.assertNotIn("content_length", element["fields"])

                if document_exporter.EXPORTER_ARCHIVE_NAME in element:
                    fname = (
                        self.target / element[document_exporter.EXPORTER_ARCHIVE_NAME]
                    )
                    self.assertIsFile(fname)

                    with Path(fname).open("rb") as f:
                        checksum = hashlib.sha256(f.read()).hexdigest()
                    self.assertEqual(checksum, element["fields"]["archive_checksum"])

            elif element["model"] == "documents.note":
                self.assertEqual(element["fields"]["note"], self.note.note)
                self.assertEqual(element["fields"]["document"], self.d1.id)
                self.assertEqual(element["fields"]["user"], self.user.id)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            Document.objects.all().delete()
            Correspondent.objects.all().delete()
            DocumentType.objects.all().delete()
            Tag.objects.all().delete()
            Permission.objects.all().delete()
            UserObjectPermission.objects.all().delete()
            GroupObjectPermission.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)

            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)
            self.assertEqual(Tag.objects.count(), 1)
            self.assertEqual(Correspondent.objects.count(), 1)
            self.assertEqual(DocumentType.objects.count(), 1)
            self.assertEqual(StoragePath.objects.count(), 1)
            self.assertEqual(Document.objects.get(id=self.d1.id).title, "wow1")
            self.assertEqual(Document.objects.get(id=self.d2.id).title, "wow2")
            self.assertEqual(Document.objects.get(id=self.d3.id).title, "wow2")
            self.assertEqual(Document.objects.get(id=self.d4.id).title, "wow_dec")
            self.assertEqual(GroupObjectPermission.objects.count(), 1)
            self.assertEqual(UserObjectPermission.objects.count(), 1)
            self.assertEqual(Permission.objects.count(), num_permission_objects)
            messages = check_sanity()
            # everything is alright after the test
            self.assertFalse(messages.has_error)
            self.assertFalse(messages.has_warning)

    def test_exporter_with_filename_format(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        with override_settings(
            FILENAME_FORMAT="{created_year}/{correspondent}/{title}",
        ):
            self.test_exporter(use_filename_format=True)

    def test_exporter_includes_share_links_and_bundles(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        share_link = ShareLink.objects.create(
            slug="share-link-slug",
            document=self.d1,
            owner=self.user,
            file_version=ShareLink.FileVersion.ORIGINAL,
            expiration=timezone.now() + timedelta(days=7),
        )

        bundle_relative_path = Path("nested") / "share-bundle.zip"
        bundle_source_path = settings.SHARE_LINK_BUNDLE_DIR / bundle_relative_path
        bundle_source_path.parent.mkdir(parents=True, exist_ok=True)
        bundle_source_path.write_bytes(b"share-bundle-contents")
        bundle = ShareLinkBundle.objects.create(
            slug="share-bundle-slug",
            owner=self.user,
            file_version=ShareLink.FileVersion.ARCHIVE,
            expiration=timezone.now() + timedelta(days=7),
            status=ShareLinkBundle.Status.READY,
            size_bytes=bundle_source_path.stat().st_size,
            file_path=str(bundle_relative_path),
            built_at=timezone.now(),
        )
        bundle.documents.set([self.d1, self.d2])

        manifest = self._do_export()

        share_link_records = [
            record for record in manifest if record["model"] == "documents.sharelink"
        ]
        self.assertEqual(len(share_link_records), 1)
        self.assertEqual(share_link_records[0]["pk"], share_link.pk)
        self.assertEqual(share_link_records[0]["fields"]["document"], self.d1.pk)
        self.assertEqual(share_link_records[0]["fields"]["owner"], self.user.pk)

        share_link_bundle_records = [
            record
            for record in manifest
            if record["model"] == "documents.sharelinkbundle"
        ]
        self.assertEqual(len(share_link_bundle_records), 1)
        bundle_record = share_link_bundle_records[0]
        self.assertEqual(bundle_record["pk"], bundle.pk)
        self.assertEqual(
            bundle_record["fields"]["documents"],
            [self.d1.pk, self.d2.pk],
        )
        self.assertEqual(
            bundle_record[EXPORTER_SHARE_LINK_BUNDLE_NAME],
            "share_link_bundles/nested/share-bundle.zip",
        )
        self.assertEqual(
            bundle_record["fields"]["file_path"],
            "nested/share-bundle.zip",
        )
        self.assertIsFile(self.target / bundle_record[EXPORTER_SHARE_LINK_BUNDLE_NAME])

        with paperless_environment():
            ShareLink.objects.all().delete()
            ShareLinkBundle.objects.all().delete()
            shutil.rmtree(settings.SHARE_LINK_BUNDLE_DIR, ignore_errors=True)

            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )

            imported_share_link = ShareLink.objects.get(pk=share_link.pk)
            self.assertEqual(imported_share_link.document_id, self.d1.pk)
            self.assertEqual(imported_share_link.owner_id, self.user.pk)
            self.assertEqual(
                imported_share_link.file_version,
                ShareLink.FileVersion.ORIGINAL,
            )

            imported_bundle = ShareLinkBundle.objects.get(pk=bundle.pk)
            imported_bundle_path = imported_bundle.absolute_file_path
            self.assertEqual(imported_bundle.owner_id, self.user.pk)
            self.assertEqual(
                list(
                    imported_bundle.documents.order_by("pk").values_list(
                        "pk",
                        flat=True,
                    ),
                ),
                [self.d1.pk, self.d2.pk],
            )
            self.assertEqual(imported_bundle.file_path, "nested/share-bundle.zip")
            self.assertIsNotNone(imported_bundle_path)
            self.assertEqual(
                imported_bundle_path.read_bytes(),
                b"share-bundle-contents",
            )

    def test_exporter_includes_ocr_templates(self) -> None:
        """
        GIVEN:
            - An OCR template with a sample document, a zone, and targets for a
              custom field and a built-in field
        WHEN:
            - The data is exported, the templates are deleted, and the export is
              imported again
        THEN:
            - The template, its zone and its targets are restored
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        template = OcrTemplateFactory(
            name="Invoice",
            owner=self.user,
            sample_document=self.d1,
        )
        zone = OcrTemplateZoneFactory(template=template, name="Number")
        cf_target = OcrTemplateTargetFactory(
            template=template,
            target=OcrTemplateTarget.TargetType.CUSTOM_FIELD,
            custom_field=self.cf1,
            template_text="",
            source_zones=["Number"],
            combine_format="INV-{Number}",
            order=0,
        )
        title_target = OcrTemplateTargetFactory(
            template=template,
            template_text="Invoice {{ zones['Number'] }}",
            order=1,
        )

        manifest = self._do_export()

        exported_models = [record["model"] for record in manifest]
        self.assertEqual(exported_models.count("documents.ocrtemplate"), 1)
        self.assertEqual(exported_models.count("documents.ocrtemplatezone"), 1)
        self.assertEqual(exported_models.count("documents.ocrtemplatetarget"), 2)

        with paperless_environment():
            OcrTemplate.objects.all().delete()

            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )

            imported = OcrTemplate.objects.get(pk=template.pk)
            self.assertEqual(
                list(imported.zones.values_list("pk", flat=True)),
                [zone.pk],
            )
            self.assertEqual(
                list(
                    imported.targets.values_list(
                        "pk",
                        "target",
                        "custom_field_id",
                        "template_text",
                        "source_zones",
                        "combine_format",
                    ),
                ),
                [
                    (
                        cf_target.pk,
                        OcrTemplateTarget.TargetType.CUSTOM_FIELD,
                        self.cf1.pk,
                        "",
                        ["Number"],
                        "INV-{Number}",
                    ),
                    (
                        title_target.pk,
                        OcrTemplateTarget.TargetType.TITLE,
                        None,
                        "Invoice {{ zones['Number'] }}",
                        [],
                        "",
                    ),
                ],
            )

    def test_update_export_changed_time(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        self._do_export()
        self.assertIsFile(self.target / "manifest.json")

        st_mtime_1 = (self.target / "manifest.json").stat().st_mtime

        with mock.patch(
            "documents.export.sinks.copy_file_with_basic_stats",
        ) as m:
            self._do_export()
            m.assert_not_called()

        self.assertIsFile(self.target / "manifest.json")
        st_mtime_2 = (self.target / "manifest.json").stat().st_mtime

        Path(self.d1.source_path).touch()

        with mock.patch(
            "documents.export.sinks.copy_file_with_basic_stats",
        ) as m:
            self._do_export()
            self.assertEqual(m.call_count, 1)

        st_mtime_3 = (self.target / "manifest.json").stat().st_mtime
        self.assertIsFile(self.target / "manifest.json")

        self.assertNotEqual(st_mtime_1, st_mtime_2)
        self.assertNotEqual(st_mtime_2, st_mtime_3)

        self._do_export(compare_json=True)
        st_mtime_4 = (self.target / "manifest.json").stat().st_mtime
        self.assertEqual(st_mtime_3, st_mtime_4)

    def test_update_export_changed_checksum(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        self._do_export()

        self.assertIsFile(self.target / "manifest.json")

        with mock.patch(
            "documents.export.sinks.copy_file_with_basic_stats",
        ) as m:
            self._do_export()
            m.assert_not_called()

        self.assertIsFile(self.target / "manifest.json")

        self.d2.checksum = "asdfasdgf3"
        self.d2.save()

        with mock.patch(
            "documents.export.sinks.copy_file_with_basic_stats",
        ) as m:
            self._do_export(compare_checksums=True)
            self.assertEqual(m.call_count, 1)

        self.assertIsFile(self.target / "manifest.json")

    def test_update_export_deleted_document(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        manifest = self._do_export()

        self.assertTrue(len(manifest), 7)
        doc_from_manifest = self._get_document_from_manifest(manifest, self.d3.id)
        self.assertIsFile(
            str(self.target / doc_from_manifest[EXPORTER_FILE_NAME]),
        )
        self.d3.hard_delete()

        manifest = self._do_export()
        self.assertRaises(
            ValueError,
            self._get_document_from_manifest,
            manifest,
            self.d3.id,
        )
        self.assertIsFile(
            self.target / doc_from_manifest[EXPORTER_FILE_NAME],
        )

        manifest = self._do_export(delete=True)
        self.assertIsNotFile(
            self.target / doc_from_manifest[EXPORTER_FILE_NAME],
        )

        self.assertTrue(len(manifest), 6)

    @override_settings(FILENAME_FORMAT="{title}/{correspondent}")
    def test_update_export_changed_location(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        self._do_export(use_filename_format=True)
        self.assertIsFile(self.target / "wow1" / "c.pdf")

        self.assertIsFile(self.target / "manifest.json")

        self.d1.title = "new_title"
        self.d1.save()
        self._do_export(use_filename_format=True, delete=True)
        self.assertIsNotFile(self.target / "wow1" / "c.pdf")
        self.assertIsNotDir(self.target / "wow1")
        self.assertIsFile(self.target / "new_title" / "c.pdf")
        self.assertIsFile(self.target / "manifest.json")
        self.assertIsFile(self.target / "wow2" / "none.pdf")
        self.assertIsFile(
            self.target / "wow2" / "none_01.pdf",
        )

    def test_export_missing_files(self) -> None:
        target = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, target)
        Document.objects.create(
            checksum="AAAAAAAAAAAAAAAAA",
            title="wow",
            filename="0000010.pdf",
            mime_type="application/pdf",
        )
        with self.assertRaises(FileNotFoundError):
            call_command("document_exporter", target, skip_checks=True)

    def test_export_zipped(self) -> None:
        """
        GIVEN:
            - Request to export documents to zipfile
        WHEN:
            - Documents are exported
        THEN:
            - Zipfile is created
            - Zipfile contains exported files
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        args = ["document_exporter", self.target, "--zip"]

        call_command(*args, skip_checks=True)

        expected_file = str(
            self.target / f"export-{timezone.localdate().isoformat()}.zip",
        )

        self.assertIsFile(expected_file)

        with ZipFile(expected_file) as zip:
            self.assertEqual(len(zip.namelist()), 11)
            self.assertIn("manifest.json", zip.namelist())
            self.assertIn("metadata.json", zip.namelist())

    def test_export_zipped_format(self) -> None:
        """
        GIVEN:
            - Request to export documents to zipfile
            - Export is following filename formatting
        WHEN:
            - Documents are exported
        THEN:
            - Zipfile is created
            - Zipfile contains exported files
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        args = ["document_exporter", self.target, "--zip", "--use-filename-format"]

        with override_settings(
            FILENAME_FORMAT="{created_year}/{correspondent}/{title}",
        ):
            call_command(*args, skip_checks=True)

        expected_file = str(
            self.target / f"export-{timezone.localdate().isoformat()}.zip",
        )

        self.assertIsFile(expected_file)

        with ZipFile(expected_file) as zip:
            # Extras are from the directories, which also appear in the listing
            self.assertEqual(len(zip.namelist()), 14)
            self.assertIn("manifest.json", zip.namelist())
            self.assertIn("metadata.json", zip.namelist())

    def test_export_zipped_with_delete(self) -> None:
        """
        GIVEN:
            - Request to export documents to zipfile
            - There is one existing file in the target
            - There is one existing directory in the target
        WHEN:
            - Documents are exported
            - deletion of existing files is requested
        THEN:
            - Zipfile is created
            - Zipfile contains exported files
            - The existing file and directory in target are removed
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        # Create stuff in target directory
        existing_file = self.target / "test.txt"
        existing_file.touch()
        existing_dir = self.target / "somedir"
        existing_dir.mkdir(parents=True)

        self.assertIsFile(existing_file)
        self.assertIsDir(existing_dir)

        args = ["document_exporter", self.target, "--zip", "--delete"]

        call_command(*args, skip_checks=True)

        expected_file = str(
            self.target / f"export-{timezone.localdate().isoformat()}.zip",
        )

        self.assertIsFile(expected_file)
        self.assertIsNotFile(existing_file)
        self.assertIsNotDir(existing_dir)

        with ZipFile(expected_file) as zip:
            self.assertEqual(len(zip.namelist()), 11)
            self.assertIn("manifest.json", zip.namelist())
            self.assertIn("metadata.json", zip.namelist())

    def test_export_target_not_exists(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory that doesn't exist
        WHEN:
            - Export command is called
        THEN:
            - Error is raised
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            args = ["document_exporter", str(Path(tmp_dir) / "does-not-exist")]

            with self.assertRaises(CommandError) as e:
                call_command(*args, skip_checks=True)

            self.assertEqual("That path doesn't exist", str(e.exception))

    def test_export_target_exists_but_is_file(self) -> None:
        """
        GIVEN:
            - Request to export documents to file instead of directory
        WHEN:
            - Export command is called
        THEN:
            - Error is raised
        """

        with tempfile.NamedTemporaryFile() as tmp_file:
            args = ["document_exporter", tmp_file.name]

            with self.assertRaises(CommandError) as e:
                call_command(*args, skip_checks=True)

            self.assertEqual("That path isn't a directory", str(e.exception))

    def test_export_target_not_writable(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory that's not writeable
        WHEN:
            - Export command is called
        THEN:
            - Error is raised
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            Path(tmp_dir).chmod(0o000)

            args = ["document_exporter", tmp_dir]

            with self.assertRaises(CommandError) as e:
                call_command(*args, skip_checks=True)

            self.assertEqual(
                "That path doesn't appear to be writable",
                str(e.exception),
            )

    def test_no_archive(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory
        WHEN:
            - Option no-archive is used
        THEN:
            - Manifest.json doesn't contain information about archive files
            - Documents can be imported again
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        manifest = self._do_export()
        has_archive = False
        for element in manifest:
            if element["model"] == "documents.document":
                has_archive = (
                    has_archive or document_exporter.EXPORTER_ARCHIVE_NAME in element
                )
        self.assertTrue(has_archive)

        has_archive = False
        manifest = self._do_export(no_archive=True)
        for element in manifest:
            if element["model"] == "documents.document":
                has_archive = (
                    has_archive or document_exporter.EXPORTER_ARCHIVE_NAME in element
                )
        self.assertFalse(has_archive)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            Document.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)

    def test_no_thumbnail(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory
        WHEN:
            - Option no-thumbnails is used
        THEN:
            - Manifest.json doesn't contain information about thumbnails
            - Documents can be imported again
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        manifest = self._do_export()
        has_thumbnail = False
        for element in manifest:
            if element["model"] == "documents.document":
                has_thumbnail = (
                    has_thumbnail
                    or document_exporter.EXPORTER_THUMBNAIL_NAME in element
                )
        self.assertTrue(has_thumbnail)

        has_thumbnail = False
        manifest = self._do_export(no_thumbnail=True)
        for element in manifest:
            if element["model"] == "documents.document":
                has_thumbnail = (
                    has_thumbnail
                    or document_exporter.EXPORTER_THUMBNAIL_NAME in element
                )
        self.assertFalse(has_thumbnail)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            Document.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)

    def test_split_manifest(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory
        WHEN:
            - Option split_manifest is used
        THEN:
            - Main manifest.json file doesn't contain information about documents
            - Documents can be imported again
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        manifest = self._do_export(split_manifest=True)
        has_document = False
        for element in manifest:
            has_document = has_document or element["model"] == "documents.document"
        self.assertFalse(has_document)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            self.assertEqual(CustomFieldInstance.objects.count(), 1)
            Document.objects.all().delete()
            CustomFieldInstance.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)
            self.assertEqual(CustomFieldInstance.objects.count(), 1)

    def _export_import_barcodes(self, *, split_manifest: bool) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")
        DocumentBarcodeFactory(document=self.d1, value="https://example.com")
        DocumentBarcodeFactory(document=self.d2, page=2, value="DE8937")

        self._do_export(split_manifest=split_manifest)

        with paperless_environment():
            Document.objects.all().delete()
            self.assertEqual(DocumentBarcode.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(
                set(DocumentBarcode.objects.values_list("document", "page", "value")),
                {(self.d1.pk, 1, "https://example.com"), (self.d2.pk, 2, "DE8937")},
            )

    def test_export_import_barcodes(self) -> None:
        self._export_import_barcodes(split_manifest=False)

    def test_export_import_barcodes_split_manifest(self) -> None:
        self._export_import_barcodes(split_manifest=True)

    def test_folder_prefix(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory
        WHEN:
            - Option use_folder_prefix is used
        THEN:
            - Documents can be imported again
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        self._do_export(use_folder_prefix=True)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            Document.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)

    def test_folder_prefix_with_split(self) -> None:
        """
        GIVEN:
            - Request to export documents to directory
        WHEN:
            - Option use_folder_prefix is used
            - Option split manifest is used
        THEN:
            - Documents can be imported again
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        self._do_export(use_folder_prefix=True, split_manifest=True)

        with paperless_environment():
            self.assertEqual(Document.objects.count(), 4)
            Document.objects.all().delete()
            self.assertEqual(Document.objects.count(), 0)
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(Document.objects.count(), 4)

    def test_import_db_transaction_failed(self) -> None:
        """
        GIVEN:
            - Import from manifest started
        WHEN:
            - Import of database fails
        THEN:
            - ContentType & Permission objects are not deleted, db transaction rolled back
        """

        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        num_content_type_objects = ContentType.objects.count()
        num_permission_objects = Permission.objects.count()

        manifest = self._do_export()

        with paperless_environment():
            self.assertEqual(
                len(list(filter(lambda e: e["model"] == "auth.permission", manifest))),
                num_permission_objects,
            )
            # add 1 more to db to show objects are not re-created by import
            Permission.objects.create(
                name="test",
                codename="test_perm",
                content_type_id=1,
            )
            self.assertEqual(Permission.objects.count(), num_permission_objects + 1)

            # will cause an import error
            self.user.delete()
            self.user = User.objects.create(username="temp_admin")

            with self.assertRaises(IntegrityError):
                call_command(
                    "document_importer",
                    "--no-progress-bar",
                    self.target,
                    skip_checks=True,
                )

            self.assertEqual(ContentType.objects.count(), num_content_type_objects)
            self.assertEqual(Permission.objects.count(), num_permission_objects + 1)

    def test_exporter_with_auditlog_disabled(self) -> None:
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        with override_settings(
            AUDIT_LOG_ENABLED=False,
        ):
            manifest = self._do_export(use_filename_format=True)
            for obj in manifest:
                self.assertNotEqual(obj["model"], "auditlog.logentry")

    def test_export_import_soft_deleted_document(self) -> None:
        """
        GIVEN:
            - A document with a note and custom field instance has been soft-deleted
        WHEN:
            - Export and re-import are performed
        THEN:
            - The soft-deleted document, note, and custom field instance
              survive the round-trip with deleted_at preserved
        """
        shutil.rmtree(Path(self.dirs.media_dir) / "documents")
        install_document_samples(Path(self.dirs.media_dir) / "documents")

        # d1 has self.note and self.cfi1 attached via setUp
        self.d1.delete()

        self._do_export()

        with paperless_environment():
            Document.global_objects.all().hard_delete()
            Correspondent.objects.all().delete()
            DocumentType.objects.all().delete()
            Tag.objects.all().delete()

            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )

            self.assertEqual(Document.global_objects.count(), 4)
            reimported_doc = Document.global_objects.get(pk=self.d1.pk)
            self.assertIsNotNone(reimported_doc.deleted_at)

            self.assertEqual(Note.global_objects.count(), 1)
            reimported_note = Note.global_objects.get(pk=self.note.pk)
            self.assertIsNotNone(reimported_note.deleted_at)

            self.assertEqual(CustomFieldInstance.global_objects.count(), 1)
            reimported_cfi = CustomFieldInstance.global_objects.get(pk=self.cfi1.pk)
            self.assertIsNotNone(reimported_cfi.deleted_at)

    def test_export_data_only(self) -> None:
        """
        GIVEN:
            - Request to export documents with data only
        WHEN:
            - Export command is called
        THEN:
            - No document files are exported
            - Manifest and version are exported
        """

        shutil.rmtree(self.dirs.media_dir / "documents")
        install_document_samples(self.dirs.media_dir / "documents")

        _ = self._do_export(data_only=True)

        # Manifest and version files only should be present in the exported directory
        self.assertFileCountInDir(self.target, 2)
        self.assertIsFile(self.target / "manifest.json")
        self.assertIsFile(self.target / "metadata.json")

        shutil.rmtree(self.dirs.media_dir / "documents")
        Document.objects.all().delete()

        call_command(
            "document_importer",
            "--no-progress-bar",
            "--data-only",
            self.target,
            skip_checks=True,
        )

        self.assertEqual(Document.objects.all().count(), 4)

    def test_zip_with_compare_flags_raises(self) -> None:
        """
        GIVEN:
            - A request to export to a zip file
        WHEN:
            - --compare-checksums or --compare-json is also passed
        THEN:
            - A CommandError is raised (the flags are no-ops in zip mode)
        """
        for flag in ("--compare-checksums", "--compare-json"):
            with self.subTest(flag=flag):
                with self.assertRaises(CommandError):
                    call_command(
                        "document_exporter",
                        self.target,
                        "--zip",
                        flag,
                        skip_checks=True,
                    )

    def test_compression_flags_require_zip(self) -> None:
        """
        GIVEN:
            - A request to export without --zip
        WHEN:
            - --zip-compression or --zip-compression-level is passed anyway
        THEN:
            - A CommandError is raised (the flags are meaningless without --zip)
        """
        cases = {
            "zip-compression": ["--zip-compression", "lzma"],
            "zip-compression-level": ["--zip-compression-level", "5"],
        }
        for case_id, args in cases.items():
            with self.subTest(case_id), self.assertRaises(CommandError):
                call_command(
                    "document_exporter",
                    self.target,
                    *args,
                    skip_checks=True,
                )

    def test_zip_compression_level_out_of_range_raises(self) -> None:
        """
        GIVEN:
            - A request to export to a zip file
        WHEN:
            - --zip-compression-level is outside the chosen method's valid range
        THEN:
            - A CommandError is raised
        """
        with self.assertRaises(CommandError):
            call_command(
                "document_exporter",
                self.target,
                "--zip",
                "--zip-compression",
                "deflated",
                "--zip-compression-level",
                "99",
                skip_checks=True,
            )

    def test_zip_compression_level_rejected_for_levelless_method(self) -> None:
        """
        GIVEN:
            - A request to export to a zip file with a compression method
              that ignores level entirely (stored, lzma)
        WHEN:
            - --zip-compression-level is also passed
        THEN:
            - A CommandError is raised
        """
        for method in ("stored", "lzma"):
            with self.subTest(method), self.assertRaises(CommandError):
                call_command(
                    "document_exporter",
                    self.target,
                    "--zip",
                    "--zip-compression",
                    method,
                    "--zip-compression-level",
                    "5",
                    skip_checks=True,
                )

    def test_zstd_unavailable_raises_friendly_error(self) -> None:
        """
        GIVEN:
            - A Python runtime without zstd support (< 3.14)
        WHEN:
            - --zip-compression zstd is requested
        THEN:
            - A CommandError naming the Python version requirement is raised

        zstd availability is mocked rather than relying on the actual
        runtime: on a Python 3.14+ CI leg, ZSTD is not None, so without the
        mock this check is skipped and the command falls through into the
        real export, which fails on missing document files instead of
        raising the expected CommandError.
        """
        with (
            mock.patch(
                "documents.management.commands.document_exporter.ZSTD",
                None,
            ),
            mock.patch(
                "documents.management.commands.document_exporter.compression_available",
                return_value=False,
            ),
            self.assertRaises(CommandError) as e,
        ):
            call_command(
                "document_exporter",
                self.target,
                "--zip",
                "--zip-compression",
                "zstd",
                skip_checks=True,
            )
        self.assertIn("3.14", str(e.exception))

    def test_non_zstd_unavailable_raises_generic_error(self) -> None:
        """
        GIVEN:
            - A Python runtime missing the module backing a non-zstd method
              (e.g. bz2/lzma not compiled in on a minimal build)
        WHEN:
            - That method is requested via --zip-compression
        THEN:
            - A CommandError is raised naming the method, not the
              zstd-specific "requires 3.14" message
        """
        with (
            mock.patch(
                "documents.management.commands.document_exporter.compression_available",
                return_value=False,
            ),
            self.assertRaises(CommandError) as e,
        ):
            call_command(
                "document_exporter",
                self.target,
                "--zip",
                "--zip-compression",
                "bzip2",
                skip_checks=True,
            )
        self.assertIn("bzip2", str(e.exception))
        self.assertNotIn("3.14", str(e.exception))

    def test_zip_compression_flag_resolves_to_sink_constant(self) -> None:
        """
        GIVEN:
            - A request to export to a zip file with --zip-compression lzma
        WHEN:
            - The export runs
        THEN:
            - ZipExportSink is constructed with the resolved ZIP_LZMA constant
              (whether zipfile actually compresses with the chosen method is
              Python's own contract, and ZipExportSink's own tests already
              cover the forwarding; what this command owns is resolving the
              CLI string to the right constant, so assert that resolution
              directly)
        """
        with mock.patch(
            "documents.management.commands.document_exporter.ZipExportSink",
        ) as sink_cls:
            call_command(
                "document_exporter",
                self.target,
                "--zip",
                "--zip-compression",
                "lzma",
                skip_checks=True,
            )
        sink_cls.assert_called_once_with(
            mock.ANY,
            mock.ANY,
            delete=False,
            compression=ZIP_LZMA,
            compresslevel=None,
        )

    def test_default_zip_compression_resolves_to_deflate(self) -> None:
        """
        GIVEN:
            - A request to export to a zip file with no --zip-compression flag
        WHEN:
            - The export runs
        THEN:
            - ZipExportSink is constructed with the default ZIP_DEFLATED
              constant and compresslevel=None, matching pre-existing behavior
        """
        with mock.patch(
            "documents.management.commands.document_exporter.ZipExportSink",
        ) as sink_cls:
            call_command(
                "document_exporter",
                self.target,
                "--zip",
                skip_checks=True,
            )
        sink_cls.assert_called_once_with(
            mock.ANY,
            mock.ANY,
            delete=False,
            compression=ZIP_DEFLATED,
            compresslevel=None,
        )


@pytest.mark.management
class TestCryptExportImport(
    DirectoriesMixin,
    FileSystemAssertsMixin,
    TestCase,
):
    def setUp(self) -> None:
        self.target = Path(tempfile.mkdtemp())
        return super().setUp()

    def tearDown(self) -> None:
        shutil.rmtree(self.target, ignore_errors=True)
        return super().tearDown()

    def test_export_passphrase(self) -> None:
        """
        GIVEN:
            - A mail account exists
        WHEN:
            - Export command is called
            - Passphrase is provided
        THEN:
            - Output password is not plaintext
        """
        MailAccount.objects.create(
            name="Test Account",
            imap_server="test.imap.com",
            username="myusername",
            password="mypassword",
        )

        app = SocialApp.objects.create(
            provider="test",
            name="test",
            client_id="test",
        )
        account = SocialAccount.objects.create(
            user=User.objects.first(),
            provider="test",
            uid="test",
        )
        SocialToken.objects.create(
            app=app,
            account=account,
            token="test",
            token_secret="test",
        )

        call_command(
            "document_exporter",
            "--no-progress-bar",
            "--passphrase",
            "securepassword",
            self.target,
            skip_checks=True,
        )

        self.assertIsFile(self.target / "metadata.json")
        self.assertIsFile(self.target / "manifest.json")

        data = json.loads((self.target / "manifest.json").read_text())

        mail_accounts = list(
            filter(lambda r: r["model"] == "paperless_mail.mailaccount", data),
        )

        self.assertEqual(len(mail_accounts), 1)

        mail_account_data = mail_accounts[0]

        self.assertNotEqual(mail_account_data["fields"]["password"], "mypassword")

        MailAccount.objects.all().delete()

        call_command(
            "document_importer",
            "--no-progress-bar",
            "--passphrase",
            "securepassword",
            self.target,
            skip_checks=True,
        )

        account = MailAccount.objects.first()

        self.assertIsNotNone(account)
        self.assertEqual(account.password, "mypassword")

        social_token = SocialToken.objects.first()
        self.assertIsNotNone(social_token)

    def test_import_passphrase_with_float_field(self) -> None:
        """
        GIVEN:
            - An application configuration with a float field set
        WHEN:
            - Export and import are run with a passphrase
        THEN:
            - The import succeeds and the float value is preserved
        """
        ApplicationConfiguration.objects.update_or_create(
            pk=1,
            defaults={"rotate_pages_threshold": 12.5},
        )

        call_command(
            "document_exporter",
            "--no-progress-bar",
            "--passphrase",
            "securepassword",
            self.target,
            skip_checks=True,
        )

        ApplicationConfiguration.objects.all().delete()

        call_command(
            "document_importer",
            "--no-progress-bar",
            "--passphrase",
            "securepassword",
            self.target,
            skip_checks=True,
        )

        self.assertEqual(
            ApplicationConfiguration.objects.get().rotate_pages_threshold,
            12.5,
        )

    def test_import_crypt_no_passphrase(self) -> None:
        """
        GIVEN:
            - A mail account exists
        WHEN:
            - Export command is called
            - Passphrase is provided
            - Import command is called
            - No passphrase is given
        THEN:
            - An error is raised for the issue
        """
        call_command(
            "document_exporter",
            "--no-progress-bar",
            "--passphrase",
            "securepassword",
            self.target,
            skip_checks=True,
        )

        with self.assertRaises(CommandError) as err:
            call_command(
                "document_importer",
                "--no-progress-bar",
                self.target,
                skip_checks=True,
            )
            self.assertEqual(
                err.msg,
                "No passphrase was given, but this export contains encrypted fields",
            )

    def test_export_warn_plaintext(self) -> None:
        """
        GIVEN:
            - A mail account exists
        WHEN:
            - Export command is called
            - No passphrase is provided
        THEN:
            - Output password is plaintext
            - Warning is output
        """
        MailAccount.objects.create(
            name="Test Account",
            imap_server="test.imap.com",
            username="myusername",
            password="mypassword",
        )

        stdout = StringIO()

        call_command(
            "document_exporter",
            "--no-progress-bar",
            str(self.target),
            stdout=stdout,
            skip_checks=True,
        )
        stdout.seek(0)
        self.assertIn(
            ("No passphrase was given, sensitive fields will be in plaintext"),
            stdout.read(),
        )


@pytest.mark.management
@pytest.mark.django_db
class TestExportDerivedFileNameCollisions:
    def test_same_stem_different_extension_get_distinct_derived_files(
        self,
        paperless_dirs: PaperlessDirs,
        tmp_path: Path,
    ) -> None:
        """
        GIVEN:
            - Two documents with the same title and created date
            - One original is a PDF, the other a PNG, both with archive and thumbnail
        WHEN:
            - The exporter runs
        THEN:
            - Each document is exported under a distinct original, thumbnail and archive name
            - Each exported file holds its own document's content
        """
        for pk, (filename, mime_type) in enumerate(
            [("collide.pdf", "application/pdf"), ("collide.png", "image/png")],
            start=1,
        ):
            (paperless_dirs.originals_dir / filename).write_bytes(
                f"original {pk}".encode(),
            )
            (paperless_dirs.archive_dir / f"{pk:07}.pdf").write_bytes(
                f"archive {pk}".encode(),
            )
            (paperless_dirs.thumbnail_dir / f"{pk:07}.webp").write_bytes(
                f"thumbnail {pk}".encode(),
            )
            DocumentFactory(
                pk=pk,
                title="collide",
                created=date(2026, 10, 7),
                filename=filename,
                archive_filename=f"{pk:07}.pdf",
                mime_type=mime_type,
            )

        target = tmp_path / "export"
        target.mkdir()
        call_command(
            "document_exporter",
            str(target),
            "--no-progress-bar",
            skip_checks=True,
        )

        manifest = json.loads((target / "manifest.json").read_text())
        records = {r["pk"]: r for r in manifest if r["model"] == "documents.document"}

        for key in (
            EXPORTER_FILE_NAME,
            EXPORTER_THUMBNAIL_NAME,
            EXPORTER_ARCHIVE_NAME,
        ):
            assert records[1][key] != records[2][key]

        for pk in (1, 2):
            record = records[pk]
            assert (target / record[EXPORTER_FILE_NAME]).read_text() == f"original {pk}"
            assert (
                target / record[EXPORTER_THUMBNAIL_NAME]
            ).read_text() == f"thumbnail {pk}"
            assert (
                target / record[EXPORTER_ARCHIVE_NAME]
            ).read_text() == f"archive {pk}"

    def test_long_titles_export_within_file_name_limit(
        self,
        paperless_dirs: PaperlessDirs,
        tmp_path: Path,
    ) -> None:
        """
        GIVEN:
            - Two documents with the same created date and the same title
            - The title alone is longer than 255 bytes and contains umlauts
        WHEN:
            - The exporter runs
        THEN:
            - The export finishes with distinct original, thumbnail and archive names
            - Every exported file name fits in the byte limit
            - Each exported file holds its own document's content
        """
        for pk in (1, 2):
            (paperless_dirs.originals_dir / f"{pk:07}.pdf").write_bytes(
                f"original {pk}".encode(),
            )
            (paperless_dirs.archive_dir / f"{pk:07}.pdf").write_bytes(
                f"archive {pk}".encode(),
            )
            (paperless_dirs.thumbnail_dir / f"{pk:07}.webp").write_bytes(
                f"thumbnail {pk}".encode(),
            )
            DocumentFactory(
                pk=pk,
                title="Bestellbestätigung " * 15,
                created=date(2026, 10, 15),
                filename=f"{pk:07}.pdf",
                archive_filename=f"{pk:07}.pdf",
                mime_type="application/pdf",
            )

        target = tmp_path / "export"
        target.mkdir()
        call_command(
            "document_exporter",
            str(target),
            "--no-progress-bar",
            skip_checks=True,
        )

        manifest = json.loads((target / "manifest.json").read_text())
        records = {r["pk"]: r for r in manifest if r["model"] == "documents.document"}

        for key in (
            EXPORTER_FILE_NAME,
            EXPORTER_THUMBNAIL_NAME,
            EXPORTER_ARCHIVE_NAME,
        ):
            assert records[1][key] != records[2][key]

        for pk in (1, 2):
            record = records[pk]
            for key, content in (
                (EXPORTER_FILE_NAME, f"original {pk}"),
                (EXPORTER_THUMBNAIL_NAME, f"thumbnail {pk}"),
                (EXPORTER_ARCHIVE_NAME, f"archive {pk}"),
            ):
                assert (
                    len(Path(record[key]).name.encode())
                    <= Document.MAX_PUBLIC_FILENAME_BYTES
                )
                assert (target / record[key]).read_text() == content
