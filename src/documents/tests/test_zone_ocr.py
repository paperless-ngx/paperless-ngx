"""Tests for the zone-based OCR extraction engine."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

import pytest
from babel import Locale
from django.contrib.auth.models import Group
from PIL import Image

from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import MatchingModel
from documents.models import OcrTemplate
from documents.models import OcrTemplateTarget
from documents.models import OcrTemplateZone
from documents.parsers import PageImageFormat
from documents.parsers import ParseError
from documents.versioning import get_root_document
from documents.zone_ocr import MAX_PARSED_TEXT_LENGTH
from documents.zone_ocr import ZoneExtraction
from documents.zone_ocr import ZoneOcrReason
from documents.zone_ocr import ZoneSourceFile
from documents.zone_ocr import _apply_transform
from documents.zone_ocr import _convert_value
from documents.zone_ocr import _crop_zone
from documents.zone_ocr import _date_rules
from documents.zone_ocr import _extract_zone
from documents.zone_ocr import _number_locale
from documents.zone_ocr import _ocr_text
from documents.zone_ocr import _parse_date
from documents.zone_ocr import _parse_monetary
from documents.zone_ocr import _parse_number
from documents.zone_ocr import _plan_template
from documents.zone_ocr import _prepare_target_update
from documents.zone_ocr import _render_pages
from documents.zone_ocr import _resolve_page_idx
from documents.zone_ocr import _zone_language
from documents.zone_ocr import apply_zone_plans
from documents.zone_ocr import extract_zone_preview
from documents.zone_ocr import get_templates_for_content
from documents.zone_ocr import get_templates_for_document
from documents.zone_ocr import plan_zone_extraction
from documents.zone_ocr import resolve_zone_source
from documents.zone_ocr import run_zone_extraction
from documents.zone_ocr import zone_results_written
from paperless_testing.factories import CustomFieldFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import OcrTemplateFactory
from paperless_testing.factories import OcrTemplateTargetFactory
from paperless_testing.factories import OcrTemplateZoneFactory
from paperless_testing.factories import UserFactory
from paperless_testing.permissions import grant_global
from paperless_testing.permissions import grant_object

if TYPE_CHECKING:
    from collections.abc import Callable
    from unittest.mock import MagicMock

    from django.contrib.auth.models import User
    from pytest_django.fixtures import DjangoCaptureOnCommitCallbacks
    from pytest_django.fixtures import SettingsWrapper
    from pytest_mock import MockerFixture

    from documents.zone_ocr import TargetOcrResult
    from documents.zone_ocr import TemplatePlan
    from paperless_testing.dirs import PaperlessDirs


EN = Locale.parse("en")
DE = Locale.parse("de")
ENG_DATES = _date_rules("eng")
FR = Locale.parse("fr")


def make_template(name: str, **kwargs: Any) -> OcrTemplate:
    """Build a saved template, 100x50 by default."""
    kwargs.setdefault("source_width", 100)
    kwargs.setdefault("source_height", 50)
    return OcrTemplateFactory(name=name, **kwargs)


def make_zone(template: OcrTemplate, name: str, **kwargs: Any) -> OcrTemplateZone:
    """Build a 20x10 zone at the origin of the template."""
    return OcrTemplateZoneFactory(
        template=template,
        name=name,
        width=20,
        height=10,
        **kwargs,
    )


def make_target(
    template: OcrTemplate,
    target: str,
    template_text: str,
    **kwargs: Any,
) -> OcrTemplateTarget:
    """Build a target writing the rendered template text to a field."""
    return OcrTemplateTargetFactory(
        template=template,
        target=target,
        template_text=template_text,
        **kwargs,
    )


def make_filled_target(
    template: OcrTemplate,
    zone_name: str,
    target: str = OcrTemplateTarget.TargetType.TITLE,
    custom_field: CustomField | None = None,
    **zone_kwargs: Any,
) -> OcrTemplateZone:
    """Build a zone and a target holding only its value, as migrated from 3.6.x."""
    zone = make_zone(template, zone_name, **zone_kwargs)
    make_target(
        template,
        target,
        f'{{{{ zones["{zone_name}"] }}}}',
        custom_field=custom_field,
    )
    return zone


def ocr_outputs(*values: str) -> list[subprocess.CompletedProcess[str]]:
    """Build one successful fake OCR process result per extracted text."""
    return [
        subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
        for value in values
    ]


def plan_template(
    document: Document,
    page_images: dict[int, Path],
    template: OcrTemplate,
    tmp_path: Path,
) -> TemplatePlan:
    """Plan one template over rendered pages."""
    return _plan_template(
        document.page_count,
        page_images,
        template,
        list(template.zones.all()),
        list(template.targets.all()),
        tmp_path,
    )


def plan_and_apply_template(
    document: Document,
    page_images: dict[int, Path],
    template: OcrTemplate,
    tmp_path: Path,
) -> list[TargetOcrResult]:
    """Plan one template over rendered pages and apply it to the root document."""
    plan = plan_template(document, page_images, template, tmp_path)
    return apply_zone_plans(get_root_document(document), [plan], label="test")


def make_visible_template(name: str, **kwargs: Any) -> OcrTemplate:
    """Build a 100x100 template matching "Northwind"."""
    kwargs.setdefault("match", "Northwind")
    kwargs.setdefault("source_height", 100)
    return make_template(name, **kwargs)


class TestZoneExtraction:
    """Tests for single-zone cropping, extraction and preview."""

    @pytest.fixture
    def page(self, tmp_path: Path) -> Path:
        page = tmp_path / "page.png"
        with Image.new("RGB", (200, 100), "white") as image:
            image.paste("black", (20, 10, 60, 30))
            image.save(page)
        return page

    @pytest.fixture
    def zone(self) -> OcrTemplateZone:
        return OcrTemplateZone(
            name="Account",
            x=10,
            y=5,
            width=20,
            height=10,
            transform="uppercase",
            ocr_language="eng",
        )

    @pytest.fixture(autouse=True)
    def scratch_dir(self, settings: SettingsWrapper, tmp_path: Path) -> None:
        settings.SCRATCH_DIR = tmp_path

    def test_crop_scales_coordinates(
        self,
        page: Path,
        zone: OcrTemplateZone,
    ) -> None:
        """
        GIVEN:
            - A zone and a page image rendered at a different size than the zone's
        WHEN:
            - The zone is cropped
        THEN:
            - The zone coordinates are scaled to the image and the crop is black
        """
        with _crop_zone(page, zone, 100, 50) as cropped:
            assert cropped.size == (40, 20)
            assert cropped.getextrema() == ((0, 0), (0, 0), (0, 0))

    def test_crop_defaults_to_image_dimensions(
        self,
        page: Path,
        zone: OcrTemplateZone,
    ) -> None:
        """
        GIVEN:
            - A zone and a page with unknown (zero) reference dimensions
        WHEN:
            - The zone is cropped
        THEN:
            - The image's own dimensions are used for the crop
        """
        with _crop_zone(page, zone, 0, 0) as cropped:
            assert cropped.size == (20, 10)
            assert cropped.getpixel((0, 0)) == (255, 255, 255)
            assert cropped.getpixel((19, 9)) == (0, 0, 0)

    @pytest.mark.parametrize(
        ("orientation", "source_size", "zone_origin", "expected_colour"),
        [
            pytest.param(6, (100, 200), (10, 120), (0, 0, 255), id="rotated-bottom"),
            pytest.param(6, (100, 200), (10, 20), (255, 0, 0), id="rotated-top"),
            pytest.param(None, (200, 100), (120, 10), (0, 0, 255), id="untagged"),
        ],
    )
    def test_crop_applies_exif_orientation(
        self,
        zone: OcrTemplateZone,
        tmp_path: Path,
        orientation: int | None,
        source_size: tuple[int, int],
        zone_origin: tuple[int, int],
        expected_colour: tuple[int, int, int],
    ) -> None:
        """
        GIVEN:
            - A 200x100 image, red on the left and blue on the right, with an
              EXIF orientation of 6 (displayed rotated clockwise) or no tag
            - A zone in the coordinates of the displayed image
        WHEN:
            - The zone is cropped
        THEN:
            - The crop is taken from the displayed image, not the stored pixels
        """
        page = tmp_path / "oriented.png"
        with Image.new("RGB", (200, 100), (255, 0, 0)) as image:
            image.paste((0, 0, 255), (100, 0, 200, 100))
            exif = Image.Exif()
            if orientation is not None:
                exif[0x0112] = orientation
            image.save(page, exif=exif)
        zone.x, zone.y = zone_origin
        zone.width, zone.height = 50, 40

        with _crop_zone(page, zone, *source_size) as cropped:
            assert cropped.size == (50, 40)
            assert cropped.getcolors() == [(2000, expected_colour)]

    def test_crop_clamps_to_image(
        self,
        page: Path,
        zone: OcrTemplateZone,
    ) -> None:
        """
        GIVEN:
            - A zone that extends past the edge of the page image
        WHEN:
            - The zone is cropped
        THEN:
            - The crop is clamped to the image bounds
        """
        zone.x, zone.y = 90, 40
        with _crop_zone(page, zone, 100, 50) as cropped:
            assert cropped.size == (20, 20)

    def test_tiny_crop_skips_reader(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A zone with zero width
        WHEN:
            - The zone is extracted
        THEN:
            - No text or value is returned and the reader is never run
        """
        zone.width = 0
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text is None
        assert result.value is None
        mock_zone_ocr_run.assert_not_called()

    def test_unreadable_image_skips_reader(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A page file that is not a valid image
        WHEN:
            - The zone is extracted
        THEN:
            - No text or value is returned and the reader is never run
        """
        page.write_bytes(b"not an image")
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text is None
        assert result.value is None
        mock_zone_ocr_run.assert_not_called()

    def test_text_extraction_retains_raw_text_and_transforms(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A zone with an uppercase transform and a reader returning padded text
        WHEN:
            - The zone is extracted
        THEN:
            - The reader receives the cropped image with the expected arguments
            - The stripped raw text is retained and the transformed value returned
        """

        def read_crop(
            args: list[str],
            **kwargs: Any,
        ) -> subprocess.CompletedProcess[str]:
            with Image.open(args[1]) as crop:
                assert crop.size == (40, 20)
                assert crop.getpixel((0, 0)) == (0, 0, 0)
            return subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout="  account abc\n",
                stderr="",
            )

        mock_zone_ocr_run.side_effect = read_crop
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text == "account abc"
        assert result.value == "ACCOUNT ABC"
        assert mock_zone_ocr_run.call_args.args[0][-4:] == ["-l", "eng", "--psm", "6"]
        assert mock_zone_ocr_run.call_args.kwargs["timeout"] == 30

    @pytest.mark.parametrize(
        ("mode", "expected_mode"),
        [
            pytest.param("CMYK", "RGB", id="cmyk-is-converted"),
            pytest.param("I;16", "I;16", id="16-bit-is-kept"),
        ],
    )
    def test_ocr_accepts_crops_png_cannot_store_directly(
        self,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
        mode: str,
        expected_mode: str,
    ) -> None:
        """
        GIVEN:
            - A cropped zone image in a mode and a reader returning text
        WHEN:
            - The crop is OCRed
        THEN:
            - The reader's text is returned instead of an exception being raised
            - The file handed to the reader is a readable PNG, converted to RGB only
              when PNG cannot store the mode
        """

        def read_crop(
            args: list[str],
            **kwargs: Any,
        ) -> subprocess.CompletedProcess[str]:
            with Image.open(args[1]) as crop:
                assert crop.format == "PNG"
                assert crop.size == (40, 20)
                assert crop.mode == expected_mode
                crop.load()
            return subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout="ACCOUNT 123\n",
                stderr="",
            )

        mock_zone_ocr_run.side_effect = read_crop
        with Image.new(mode, (40, 20)) as cropped:
            assert _ocr_text(cropped, zone, tmp_path) == "ACCOUNT 123"
        mock_zone_ocr_run.assert_called_once()

    def test_no_text_returns_no_value(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A reader that returns only whitespace
        WHEN:
            - The zone is extracted
        THEN:
            - No text or value is returned
        """
        mock_zone_ocr_run.return_value.stdout = " \n"
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text is None
        assert result.value is None

    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(subprocess.TimeoutExpired("tesseract", 30), id="timeout"),
            pytest.param(
                subprocess.CalledProcessError(1, "tesseract", stderr="failure"),
                id="called-process-error-with-stderr",
            ),
            pytest.param(
                subprocess.CalledProcessError(1, "tesseract"),
                id="called-process-error-without-stderr",
            ),
        ],
    )
    def test_reader_failures_return_no_value(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
        error: Exception,
    ) -> None:
        """
        GIVEN:
            - A reader that fails with a timeout or process error
        WHEN:
            - The zone is extracted
        THEN:
            - No text or value is returned
        """
        mock_zone_ocr_run.side_effect = error
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text is None
        assert result.value is None

    @pytest.mark.parametrize(
        "reader_kwargs",
        [
            pytest.param(
                {"side_effect": RuntimeError("reader failed")},
                id="reader-raises",
            ),
            pytest.param({"return_value": []}, id="nothing-found"),
        ],
    )
    def test_barcode_without_value_returns_no_value(
        self,
        mocker: MockerFixture,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        reader_kwargs: dict[str, Any],
    ) -> None:
        """
        GIVEN:
            - A QR code zone and a barcode reader that either raises or finds
              no barcode
        WHEN:
            - The zone is extracted
        THEN:
            - No text or value is returned
        """
        mocker.patch("zxingcpp.read_barcodes", **reader_kwargs)
        zone.transform = "qr_code"
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text is None
        assert result.value is None

    def test_preview_unavailable_page_returns_empty_result(
        self,
        page: Path,
        zone: OcrTemplateZone,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A zone that targets a page that is not available
        WHEN:
            - A preview is requested
        THEN:
            - An empty result is returned and the reader is never run
        """
        zone.page = 2
        assert (
            extract_zone_preview(page, zone, 100, 50, 1, is_image=True)
            == ZoneExtraction()
        )
        mock_zone_ocr_run.assert_not_called()

    def test_date_transform_uses_zone_format(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A date zone with a custom date format
        WHEN:
            - The zone is extracted from text in that format
        THEN:
            - The raw text is retained and the value is an ISO date read in the
              zone's format, not the day/month order the language would assume
        """
        zone.transform = "date"
        zone.date_format = "%d/%m/%Y"
        mock_zone_ocr_run.return_value.stdout = "03/04/2025"
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text == "03/04/2025"
        assert result.value == "2025-04-03"

    @pytest.mark.parametrize(
        ("transform", "text"),
        [
            pytest.param("date", "not a date", id="date"),
            pytest.param("numeric", "abc", id="numeric"),
        ],
    )
    def test_failed_transform_yields_no_value(
        self,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
        transform: str,
        text: str,
    ) -> None:
        """
        GIVEN:
            - A date or numeric zone reading text with no date or number
        WHEN:
            - The zone is extracted
        THEN:
            - The raw text is retained for the preview and there is no value
        """
        zone.transform = transform
        mock_zone_ocr_run.return_value.stdout = text
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text == text
        assert result.value is None

    def test_barcode_extraction_bypasses_tesseract(
        self,
        mocker: MockerFixture,
        page: Path,
        zone: OcrTemplateZone,
        tmp_path: Path,
        mock_zone_ocr_run: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A QR code zone and a barcode reader returning padded text
        WHEN:
            - The zone is extracted
        THEN:
            - The barcode reader receives the cropped image
            - The raw text is kept as read and the value is stripped
            - The text reader is never run and the image is closed afterwards
        """
        read_barcodes = mocker.patch("zxingcpp.read_barcodes")
        zone.transform = "qr_code"

        def read_crop(image: Image.Image) -> list[MagicMock]:
            assert image.size == (40, 20)
            assert image.getpixel((0, 0)) == (0, 0, 0)
            return [mocker.MagicMock(text="  https://example.com  ")]

        read_barcodes.side_effect = read_crop
        result = _extract_zone(page, zone, 100, 50, tmp_path)
        assert result.raw_text == "  https://example.com  "
        assert result.value == "https://example.com"
        mock_zone_ocr_run.assert_not_called()
        with pytest.raises(ValueError):
            read_barcodes.call_args.args[0].getpixel((0, 0))


@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestSavedZoneExtraction:
    """Tests for extracting zones from a saved template and writing the results."""

    @pytest.fixture
    def document(self) -> Document:
        return DocumentFactory(title="Original", mime_type="image/png")

    @pytest.fixture
    def page(self, document: Document) -> Path:
        with Image.new("RGB", (200, 100), "white") as image:
            image.save(document.source_path, format="PNG")
        return document.source_path

    @pytest.fixture
    def template(self) -> OcrTemplate:
        return make_template("Account")

    def test_combines_zones_and_writes_each_field_once(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Two zones and a title target that combines them
        WHEN:
            - The template is processed
        THEN:
            - The combined value is written to the title with a single save
        """
        make_zone(template, "First")
        make_zone(template, "Second")
        make_target(
            template,
            "title",
            '{{ combine("{Second} / {First}", ["First", "Second"]) }}',
        )
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout="one", stderr=""),
            subprocess.CompletedProcess(args=[], returncode=0, stdout="two", stderr=""),
        ]
        save = mocker.patch.object(document, "save", wraps=document.save)

        plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        document.refresh_from_db()
        assert document.title == "two / one"
        save.assert_called_once_with(update_fields=["title"])

    def test_converts_custom_and_builtin_fields_before_saving(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Targets for the title, ASN, created date and a boolean custom field
        WHEN:
            - The template is processed
        THEN:
            - Each raw value is converted to its field type and saved
        """
        field = CustomFieldFactory(name="Paid", data_type="boolean")
        make_filled_target(template, "Title")
        make_filled_target(template, "ASN", "asn")
        make_filled_target(template, "Created", "created", value_type="date")
        make_filled_target(
            template,
            "Paid",
            "custom_field",
            custom_field=field,
            value_type="boolean",
        )
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
            for value in ["New title", "ASN 42", "2026-04-13", "no"]
        ]

        plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        document.refresh_from_db()
        assert document.title == "New title"
        assert document.archive_serial_number == 42
        assert document.created == date(2026, 4, 13)
        assert not document.custom_fields.get(field=field).value

    def test_invalid_field_values_preserve_existing_values(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A document with an existing custom field value
            - Targets whose ASN, created date and custom field values are
              invalid, and a zone no target uses
        WHEN:
            - The template is processed
        THEN:
            - Only the valid title is written and the other values are preserved
        """
        field = CustomFieldFactory(name="Number", data_type="integer")
        CustomFieldInstance.objects.create(
            document=document,
            field=field,
            value_int=12,
        )
        make_filled_target(template, "Title")
        make_filled_target(template, "ASN", "asn")
        make_filled_target(template, "Created", "created", value_type="date")
        make_filled_target(
            template,
            "Number",
            "custom_field",
            custom_field=field,
            value_type="number",
        )
        make_zone(template, "Unused")
        original_created = document.created
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
            for value in [
                "Valid",
                "9999999999999999999999999999999",
                "invalid",
                "abc",
                "text",
            ]
        ]

        plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        document.refresh_from_db()
        assert document.title == "Valid"
        assert document.archive_serial_number is None
        assert document.created == original_created
        assert document.custom_fields.get(field=field).value == 12

    def test_write_failure_rolls_back_template_and_restores_document(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A title target and a custom field target
            - A document save that raises after writing
        WHEN:
            - The template is processed
        THEN:
            - The template is reported as failed, the write is rolled back and
              the in-memory document is restored
        """
        field = CustomFieldFactory(name="Number", data_type="integer")
        make_filled_target(template, "Title")
        make_filled_target(
            template,
            "Number",
            "custom_field",
            custom_field=field,
            value_type="number",
        )
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout="New title",
                stderr="",
            ),
            subprocess.CompletedProcess(args=[], returncode=0, stdout="42", stderr=""),
        ]
        save = document.save

        def fail_after_save(**kwargs: Any) -> None:
            save(**kwargs)
            raise RuntimeError("save failed")

        mocker.patch.object(document, "save", side_effect=fail_after_save)

        results = plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert [result.reason for result in results] == [
            ZoneOcrReason.TEMPLATE_FAILED,
        ] * 2

        assert document.title == "Original"
        document.refresh_from_db()
        assert document.title == "Original"
        assert not document.custom_fields.exists()

    def test_first_template_with_an_accepted_value_wins(
        self,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Three templates writing the title, the first of which rejects its value
        WHEN:
            - Zone extraction runs over all of them
        THEN:
            - The title comes from the first template that produced a value
        """
        make_filled_target(template, "First", validation_regex="accepted")
        second = make_template("Second")
        make_filled_target(second, "Second")
        third = make_template("Third")
        make_filled_target(third, "Third")
        templates = list(OcrTemplate.objects.order_by("pk"))
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
            for value in ["rejected", "Second", "Third"]
        ]

        run_zone_extraction(document, templates=templates)

        document.refresh_from_db()
        assert document.title == "Second"

    def test_successful_write_bumps_modified_of_the_root(
        self,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A document and a template with a title zone
        WHEN:
            - Zone extraction writes the value
        THEN:
            - The root document's modified time is later than before the run
        """
        make_filled_target(template, "Title")
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            [],
            0,
            stdout="value",
        )
        before = Document.objects.get(pk=document.pk).modified

        results = run_zone_extraction(document, templates=[template])

        assert [result.reason for result in results] == [None]
        assert Document.objects.get(pk=document.pk).modified > before

    def test_without_a_write_leaves_modified_untouched(
        self,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A template whose only zone reads no text
        WHEN:
            - Zone extraction runs
        THEN:
            - Nothing is written and modified is unchanged
        """
        make_filled_target(template, "Title")
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            [],
            0,
            stdout="",
        )
        before = Document.objects.get(pk=document.pk).modified

        results = run_zone_extraction(document, templates=[template])

        assert [result.reason for result in results] == [ZoneOcrReason.NO_VALUE]
        assert Document.objects.get(pk=document.pk).modified == before

    def test_successful_write_does_not_reindex_per_document(
        self,
        django_capture_on_commit_callbacks: DjangoCaptureOnCommitCallbacks,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A template that writes the title
        WHEN:
            - Zone extraction runs
        THEN:
            - The only on-commit callback is the deferred file move; reindexing
              and other finishing is left to the caller
        """
        make_filled_target(template, "Title")
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            [],
            0,
            stdout="value",
        )

        with django_capture_on_commit_callbacks() as callbacks:
            run_zone_extraction(document, templates=[template])

        assert all(
            callback.__qualname__.startswith("request_file_move")
            for callback in callbacks
        )

    def test_document_run_renders_each_page_once_across_templates(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Two templates with zones on the first, last and second page of a
              two page document
        WHEN:
            - Zone extraction runs over both templates
        THEN:
            - Each page is rendered only once and the rendered files are removed
        """
        document.page_count = 2
        document.mime_type = "application/pdf"
        make_zone(template, "First", page=1)
        make_zone(template, "Last", page=-1)
        make_target(template, "title", '{{ combine("", ["First", "Last"]) }}')
        second = make_template("Second")
        make_filled_target(second, "Last again", page=2)
        document.source_path.write_bytes(b"%PDF-1.4")
        rendered = []

        def render(in_path: Path, out_stem: Path, **kwargs: Any) -> Path:
            out_path = out_stem.with_suffix(".pgm")
            with Image.new("RGB", (100, 50), "white") as image:
                image.save(out_path)
            rendered.append(out_path)
            return out_path

        mock_rasterize = mocker.patch(
            "documents.zone_ocr.rasterize_pdf_page",
            side_effect=render,
        )
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            [],
            0,
            stdout="extracted",
        )

        results = run_zone_extraction(document, templates=[template, second])

        assert [call.kwargs["page"] for call in mock_rasterize.call_args_list] == [1, 2]
        assert [result.reason for result in results] == [
            None,
            ZoneOcrReason.SUPERSEDED,
        ]
        assert not any(path.exists() for path in rendered)

    def test_zone_dimensions_override_template_dimensions(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A zone with its own source dimensions, differing from the template's
        WHEN:
            - The template is processed
        THEN:
            - The zone is cropped using the zone's dimensions
        """
        make_filled_target(
            template,
            "Title",
            zone_source_width=200,
            zone_source_height=100,
        )

        def read_crop(
            args: list[str],
            **kwargs: Any,
        ) -> subprocess.CompletedProcess[str]:
            with Image.open(args[1]) as crop:
                assert crop.size == (20, 10)
            return subprocess.CompletedProcess(args, 0, stdout="extracted")

        mock_zone_ocr_run.side_effect = read_crop

        plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert document.title == "extracted"

    def test_empty_combination_cannot_clear_a_field(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A combine format that references an unknown zone and so is empty
        WHEN:
            - The template is processed
        THEN:
            - The result has no value and the title is not cleared
        """
        make_zone(template, "Title")
        make_target(template, "title", '{{ combine("{Unknown}", ["Title"]) }}')
        mock_zone_ocr_run.return_value.stdout = "extracted"

        results = plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert results[0].reason == ZoneOcrReason.NO_VALUE
        assert results[0].value is None
        assert document.title == "Original"

    def test_unreadable_zones_report_reason_and_no_value(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Zones that are empty or rejected by regex
            - Targets that use them, get an invalid value or have no custom field
        WHEN:
            - The template is processed
        THEN:
            - Each reading and result carries its skip reason and no value, and the title
              is unchanged
        """
        make_zone(template, "Empty")
        make_zone(template, "Rejected", validation_regex="accepted")
        make_target(template, "title", '{{ combine("", ["Empty", "Rejected"]) }}')
        make_filled_target(template, "Invalid", "asn")
        make_filled_target(template, "Unassigned", "custom_field")
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
            for value in ["", "rejected", "abc", "orphan"]
        ]

        plan = plan_template(document, {0: page}, template, paperless_dirs.scratch_dir)
        results = apply_zone_plans(document, [plan], label="test")

        assert [reading.reason for reading in plan.readings] == [
            ZoneOcrReason.NO_VALUE,
            ZoneOcrReason.REGEX_MISMATCH,
            None,
            None,
        ]
        assert [(result.target, result.reason) for result in results] == [
            ("Title", ZoneOcrReason.INCOMPLETE),
            ("ASN", ZoneOcrReason.INVALID_VALUE),
            ("(no field)", ZoneOcrReason.UNASSIGNED),
        ]
        assert [result.value for result in results] == [None] * 3
        assert document.title == "Original"

    def test_failed_template_reports_rollback_and_next_template_still_runs(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A template whose ASN is taken by another document after the
              duplicate check passed, so saving it fails
            - A second template that would succeed
        WHEN:
            - Zone extraction runs over both templates
        THEN:
            - The first template is reported as failed and rolled back, and the
              second template is still applied
        """
        mocker.patch("documents.zone_ocr._asn_in_use", return_value=False)
        DocumentFactory(archive_serial_number=42)
        make_filled_target(template, "Title")
        make_filled_target(template, "Conflict", "asn")
        second = make_template("Second")
        make_filled_target(second, "Second")
        mock_zone_ocr_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout=value, stderr="")
            for value in ["Rolled back", "42", "Applied"]
        ]

        results = run_zone_extraction(document, templates=[template, second])

        assert [result.reason for result in results] == [
            ZoneOcrReason.TEMPLATE_FAILED,
            ZoneOcrReason.TEMPLATE_FAILED,
            None,
        ]
        assert [result.value for result in results] == [None, None, "Applied"]
        document.refresh_from_db()
        assert document.title == "Applied"
        assert document.archive_serial_number is None

    def test_unknown_stored_transform_fails_only_its_template(
        self,
        mock_zone_ocr_run: MagicMock,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A template whose zone has a transform value outside the choices
            - A second template that would succeed
        WHEN:
            - Zone extraction runs over both templates
        THEN:
            - The first template is reported as failed and the second template
              is still applied
        """
        make_filled_target(template, "Bogus", transform="bogus")
        second = make_template("Second")
        make_filled_target(second, "Second")
        mock_zone_ocr_run.side_effect = ocr_outputs("Ignored", "Applied")

        results = run_zone_extraction(document, templates=[template, second])

        assert [result.reason for result in results] == [
            ZoneOcrReason.TEMPLATE_FAILED,
            None,
        ]
        document.refresh_from_db()
        assert document.title == "Applied"

    def test_first_template_wins_a_field_written_by_both(
        self,
        caplog: pytest.LogCaptureFixture,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Two matching templates whose title targets both have a value
        WHEN:
            - Zone extraction runs
        THEN:
            - The first template by name sets the title, the second template's
              target is reported as superseded with a warning, and the run still
              counts as having written
        """
        make_filled_target(template, "First title")
        second = make_template("Second")
        make_filled_target(second, "Second title")
        mock_zone_ocr_run.side_effect = ocr_outputs("From first", "From second")

        with caplog.at_level(logging.WARNING, logger="paperless.zone_ocr"):
            results = run_zone_extraction(document, templates=[template, second])

        assert [(r.template, r.value, r.reason) for r in results] == [
            ("Account", "From first", None),
            ("Second", None, ZoneOcrReason.SUPERSEDED),
        ]
        assert zone_results_written(results)
        assert any(
            "Second" in message and "title" in message for message in caplog.messages
        )
        document.refresh_from_db()
        assert document.title == "From first"

    def test_single_template_logs_no_superseded_warning(
        self,
        caplog: pytest.LogCaptureFixture,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - One matching template with a title zone
        WHEN:
            - Zone extraction runs
        THEN:
            - The title is written and no warning is logged
        """
        make_filled_target(template, "Title")
        mock_zone_ocr_run.side_effect = ocr_outputs("Only")

        with caplog.at_level(logging.WARNING, logger="paperless.zone_ocr"):
            run_zone_extraction(document, templates=[template])

        assert caplog.messages == []

    def test_field_dropped_after_planning_stays_available_to_later_templates(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Two matching templates with ASN targets, where the first template's
              ASN is the ASN of another document
        WHEN:
            - Zone extraction runs
        THEN:
            - The first template's ASN is reported as duplicate_asn and the
              second template's ASN is written
        """
        DocumentFactory(archive_serial_number=42)
        make_filled_target(template, "First ASN", "asn")
        second = make_template("Second")
        make_filled_target(second, "Second ASN", "asn")
        mock_zone_ocr_run.side_effect = ocr_outputs("42", "43")

        results = run_zone_extraction(document, templates=[template, second])

        assert [r.reason for r in results] == [ZoneOcrReason.DUPLICATE_ASN, None]
        document.refresh_from_db()
        assert document.archive_serial_number == 43

    def test_later_template_writes_only_the_fields_still_free(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A first template writing the title and a second template with a
              title target and an ASN target
        WHEN:
            - Zone extraction runs
        THEN:
            - Only the second template's ASN is written, its title target is
              reported as superseded
        """
        make_filled_target(template, "First title")
        second = make_template("Second")
        make_filled_target(second, "Second title")
        make_filled_target(second, "Second ASN", "asn")
        mock_zone_ocr_run.side_effect = ocr_outputs(
            "From first",
            "From second",
            "17",
        )

        results = run_zone_extraction(document, templates=[template, second])

        assert [(r.template, r.target, r.reason) for r in results] == [
            ("Account", "Title", None),
            ("Second", "Title", ZoneOcrReason.SUPERSEDED),
            ("Second", "ASN", None),
        ]
        document.refresh_from_db()
        assert document.title == "From first"
        assert document.archive_serial_number == 17

    @pytest.mark.parametrize(
        "deleted",
        [
            pytest.param(False, id="active-document"),
            pytest.param(True, id="trashed-document"),
        ],
    )
    def test_duplicate_asn_is_dropped_and_other_fields_still_written(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
        deleted: bool,  # noqa: FBT001
    ) -> None:
        """
        GIVEN:
            - A template with a title target and an ASN target whose value is the
              ASN of another document, active or in the trash
        WHEN:
            - The template is processed
        THEN:
            - The ASN target is reported as duplicate_asn and the ASN is not
              written, while the title from the same template is written
        """
        other = DocumentFactory(archive_serial_number=42)
        if deleted:
            other.delete()
        make_filled_target(template, "Title")
        make_filled_target(template, "ASN", "asn")
        mock_zone_ocr_run.side_effect = ocr_outputs("New title", "42")

        results = plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert [(result.target, result.value, result.reason) for result in results] == [
            ("Title", "New title", None),
            ("ASN", None, ZoneOcrReason.DUPLICATE_ASN),
        ]
        document.refresh_from_db()
        assert document.title == "New title"
        assert document.archive_serial_number is None

    def test_document_keeping_its_own_asn_is_not_a_duplicate(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A document that already has ASN 42 and an ASN zone reading 42
        WHEN:
            - The template is processed
        THEN:
            - The ASN is accepted
        """
        document.archive_serial_number = 42
        document.save()
        make_filled_target(template, "ASN", "asn")
        mock_zone_ocr_run.side_effect = ocr_outputs("42")

        results = plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert [(result.value, result.reason) for result in results] == [(42, None)]
        document.refresh_from_db()
        assert document.archive_serial_number == 42

    def test_saved_extraction_matches_preview_and_rejects_invalid_value(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A zone that uppercases its text and validates it against a regex
        WHEN:
            - A valid value and then an invalid value are previewed and saved in
              turn
        THEN:
            - The preview matches the transformed text for both, the valid value
              is saved, and the invalid value leaves the saved title unchanged
        """
        zone = make_filled_target(
            template,
            "Title",
            transform="uppercase",
            validation_regex="ACCOUNT [A-Z]+",
        )

        def preview_and_save(raw_text: str) -> None:
            mock_zone_ocr_run.return_value.stdout = raw_text
            preview = extract_zone_preview(page, zone, 100, 50, 1, is_image=True)
            assert preview.raw_text == raw_text
            assert preview.value == raw_text.upper()
            plan_and_apply_template(
                document,
                {0: page},
                template,
                paperless_dirs.scratch_dir,
            )
            document.refresh_from_db()

        preview_and_save("account abc")
        assert document.title == "ACCOUNT ABC"
        preview_and_save("invalid")
        assert document.title == "ACCOUNT ABC"

    @pytest.mark.parametrize(
        ("failing_zone", "first_text", "expected_failure"),
        [
            pytest.param(
                {"validation_regex": r"\d{2}"},
                "x",
                ZoneOcrReason.REGEX_MISMATCH,
                id="regex-mismatch",
            ),
            pytest.param(
                {"page": 2},
                None,
                ZoneOcrReason.MISSING_PAGE,
                id="missing-page",
            ),
            pytest.param(
                {"transform": "date"},
                "not a date",
                ZoneOcrReason.TRANSFORM_FAILED,
                id="transform-failed",
            ),
        ],
    )
    def test_failed_zone_blocks_combined_field(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
        failing_zone: dict[str, Any],
        first_text: str | None,
        expected_failure: str,
    ) -> None:
        """
        GIVEN:
            - Three zones combined as a date in the title, where the first one fails
        WHEN:
            - The template is processed
        THEN:
            - Nothing is written, the failing zone reports its own reason and
              the target reports incomplete
        """
        make_zone(template, "Day", **failing_zone)
        make_zone(template, "Month")
        make_zone(template, "Year")
        make_target(
            template,
            "title",
            '{{ combine("{Day}.{Month}.{Year}", ["Day", "Month", "Year"]) }}',
        )
        # A zone on a missing page is never read.
        texts = ["05", "2024"] if first_text is None else [first_text, "05", "2024"]
        mock_zone_ocr_run.side_effect = ocr_outputs(*texts)

        plan = plan_template(document, {0: page}, template, paperless_dirs.scratch_dir)
        results = apply_zone_plans(document, [plan], label="test")

        assert [reading.reason for reading in plan.readings] == [
            expected_failure,
            None,
            None,
        ]
        assert [(result.value, result.reason) for result in results] == [
            (None, ZoneOcrReason.INCOMPLETE),
        ]
        document.refresh_from_db()
        assert document.title == "Original"

    def test_zone_with_no_value_is_an_optional_token(
        self,
        mock_zone_ocr_run: MagicMock,
        paperless_dirs: PaperlessDirs,
        page: Path,
        document: Document,
        template: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Two zones combined with a separator in the title, where the first reads
              nothing
        WHEN:
            - The template is processed
        THEN:
            - The remaining value is still written and reported
        """
        make_zone(template, "First")
        make_zone(template, "Second")
        make_target(
            template,
            "title",
            '{{ combine("{First} / {Second}", ["First", "Second"]) }}',
        )
        mock_zone_ocr_run.side_effect = ocr_outputs("", "two")

        results = plan_and_apply_template(
            document,
            {0: page},
            template,
            paperless_dirs.scratch_dir,
        )

        assert [(result.value, result.reason) for result in results] == [("two", None)]
        document.refresh_from_db()
        assert document.title == "two"


@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestTemplateVisibility:
    """Tests for which templates apply to a document and its requester."""

    @pytest.fixture
    def owner(self) -> User:
        user = UserFactory(username="document_owner")
        grant_global(user, "change_document")
        return user

    @pytest.fixture
    def other(self) -> User:
        user = UserFactory(username="other_owner")
        grant_global(user, "change_document")
        return user

    @pytest.fixture
    def document(self, owner: User) -> Document:
        return DocumentFactory(
            owner=owner,
            content="Northwind Power & Light statement",
        )

    @pytest.fixture
    def mine(self, owner: User) -> OcrTemplate:
        return make_visible_template("Mine", owner=owner)

    @pytest.fixture
    def unowned(self) -> OcrTemplate:
        return make_visible_template("Unowned")

    @pytest.fixture
    def private(self, other: User) -> OcrTemplate:
        return make_visible_template("Private", owner=other)

    @pytest.mark.usefixtures("private")
    def test_only_matching_owned_unowned_and_shared_templates_apply(
        self,
        owner: User,
        other: User,
        document: Document,
        mine: OcrTemplate,
        unowned: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Templates owned by the document owner, unowned, private to another
              user, shared with the owner by a user who can edit the document,
              disabled, for another sender and with no matching
        WHEN:
            - Templates are selected for the document
        THEN:
            - Only the enabled, matching, owned and shared templates apply
            - The unowned template does not, as the document has an owner
        """
        shared = make_visible_template("Shared", owner=other)
        grant_object(owner, shared, "view_ocrtemplate")
        grant_object(other, document, "change_document")
        make_visible_template("Disabled", owner=owner, enabled=False)
        make_visible_template("Other sender", owner=owner, match="Contoso")
        make_visible_template(
            "No matching",
            owner=owner,
            matching_algorithm=MatchingModel.MATCH_NONE,
        )

        assert Counter(get_templates_for_document(document)) == Counter(
            [mine, shared],
        )
        assert unowned not in get_templates_for_document(document)

    @pytest.mark.usefixtures("mine", "unowned")
    def test_group_sharing_applies(
        self,
        owner: User,
        other: User,
        document: Document,
        private: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A private template shared with a group the document owner is in,
              by a user who can edit the document
        WHEN:
            - Templates are selected for the document
        THEN:
            - The group-shared template applies
        """
        group = Group.objects.create(name="OCR users")
        owner.groups.add(group)
        grant_object(group, private, "view_ocrtemplate")
        grant_object(other, document, "change_document")

        assert private in get_templates_for_document(document)

    @pytest.mark.usefixtures("mine", "private")
    def test_unowned_documents_consider_every_template(
        self,
        other: User,
        document: Document,
        mine: OcrTemplate,
        unowned: OcrTemplate,
        private: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A document with no owner
            - Templates owned by two users and an unowned template
        WHEN:
            - Templates are selected for consumption, and for a manual run by
              one of the users
        THEN:
            - Consumption considers every template
            - The manual run is limited to templates the requester can view
        """
        document.owner = None

        assert Counter(get_templates_for_document(document)) == Counter(
            [mine, unowned, private],
        )
        assert Counter(
            get_templates_for_document(document, requester=other),
        ) == Counter([unowned, private])

    @pytest.mark.parametrize(
        ("has_owner", "expected_names"),
        [
            pytest.param(True, {"Mine", "Unowned"}, id="owner"),
            pytest.param(False, {"Mine", "Unowned", "Private"}, id="no-owner"),
        ],
    )
    @pytest.mark.usefixtures("mine", "unowned", "private")
    def test_content_selection_follows_the_owner_rule(
        self,
        owner: User,
        has_owner: bool,  # noqa: FBT001
        expected_names: set[str],
    ) -> None:
        """
        GIVEN:
            - Templates owned by two users and an unowned template, all
              matching "Northwind", and one matching only other text
        WHEN:
            - Templates are selected for unsaved text, with or without an owner
        THEN:
            - Only matching templates apply
            - An owner sees owned and unowned templates, no owner sees all
        """
        make_visible_template("Other sender", match="Contoso")

        templates = get_templates_for_content(
            "Northwind Power & Light statement",
            owner if has_owner else None,
        )

        assert {template.name for template in templates} == expected_names

    @pytest.mark.usefixtures("private")
    def test_versions_use_the_root_documents_owner(
        self,
        other: User,
        document: Document,
        mine: OcrTemplate,
        unowned: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A version document owned by another user than its root document
        WHEN:
            - Templates are selected for the version
        THEN:
            - The root document's owner decides the templates
        """
        version = DocumentFactory(
            root_document=document,
            owner=other,
            content=document.content,
        )

        assert get_templates_for_document(version) == [mine]

    @pytest.mark.usefixtures("unowned", "private")
    def test_matching_uses_the_selected_files_content(
        self,
        owner: User,
        document: Document,
        mine: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A root document and a version with different content
            - A template matching only the version's content
        WHEN:
            - Templates are selected for each
        THEN:
            - Each is matched against its own content
        """
        version = DocumentFactory(root_document=document, content="Contoso")
        contoso = make_visible_template("Contoso", match="Contoso", owner=owner)

        assert get_templates_for_document(document) == [mine]
        assert get_templates_for_document(version) == [contoso]

    @pytest.mark.usefixtures("unowned")
    def test_superuser_owner_only_gets_templates_whose_owner_can_edit(
        self,
        owner: User,
        other: User,
        document: Document,
        mine: OcrTemplate,
        private: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A document owned by a superuser, who can view every template
            - An unowned template and another user's private template
        WHEN:
            - Templates are selected for the document, before and after the
              other user is allowed to edit it
        THEN:
            - Neither applies while no one behind them can edit the document,
              so another user's template never writes to the superuser's
              documents
            - The private template applies once its owner can edit it
        """
        owner.is_superuser = True

        assert get_templates_for_document(document) == [mine]

        grant_object(other, document, "change_document")

        assert Counter(get_templates_for_document(document)) == Counter(
            [mine, private],
        )

    @pytest.mark.usefixtures("mine")
    def test_inactive_template_owner_is_ignored(
        self,
        owner: User,
        other: User,
        document: Document,
        private: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - A template shared with the document owner by a user who can edit
              the document, but is inactive
        WHEN:
            - Templates are selected for the document
        THEN:
            - The inactive user's template does not apply
        """
        grant_object(owner, private, "view_ocrtemplate")
        grant_object(other, document, "change_document")
        other.is_active = False
        other.save()

        assert private not in get_templates_for_document(document)

    @pytest.mark.usefixtures("mine")
    def test_template_owner_needs_the_global_change_permission(
        self,
        owner: User,
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A template shared with the document owner by a user who was
              granted edit rights on the document, but not the global
              permission to change documents
        WHEN:
            - Templates are selected for the document, before and after that
              user gets the global permission
        THEN:
            - The template only applies once its owner has both
        """
        author = UserFactory()
        shared = make_visible_template("Shared", owner=author)
        grant_object(owner, shared, "view_ocrtemplate")
        grant_object(author, document, "change_document")

        assert shared not in get_templates_for_document(document)

        grant_global(author, "change_document")

        assert shared in get_templates_for_document(document)

    @pytest.mark.usefixtures("mine", "private")
    def test_requester_limits_the_owners_templates(
        self,
        owner: User,
        other: User,
        document: Document,
        unowned: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Templates owned by the document owner, unowned, private to
              another user, and owned by the owner but shared with the requester
        WHEN:
            - Templates are selected for a manual run by the requester
        THEN:
            - Only templates both the owner and the requester can view are used
        """
        shared = make_visible_template("Shared", owner=owner)
        grant_object(other, shared, "view_ocrtemplate")

        assert get_templates_for_document(document, requester=other) == [shared]
        assert unowned not in get_templates_for_document(document)

    @pytest.mark.usefixtures("mine", "unowned", "private")
    def test_inactive_owner_has_no_templates(
        self,
        owner: User,
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A document whose owner is inactive
        WHEN:
            - Templates are selected for the document
        THEN:
            - No templates apply
        """
        owner.is_active = False

        assert get_templates_for_document(document) == []

    def test_extraction_never_processes_private_templates(
        self,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        mine: OcrTemplate,
        unowned: OcrTemplate,
        private: OcrTemplate,
    ) -> None:
        """
        GIVEN:
            - Owned, unowned and private templates each with a title target
            - A blank image as the document's file
        WHEN:
            - Zone extraction runs for the document
        THEN:
            - Only the owned template reports results
        """
        for template in (mine, unowned, private):
            make_filled_target(template, "Title")
        document.mime_type = "image/png"
        with Image.new("RGB", (100, 100), "white") as image:
            image.save(document.source_path, format="PNG")
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="extracted",
            stderr="",
        )

        results = run_zone_extraction(document)

        assert {result.template for result in results} == {mine.name}


class TestApplyTransform:
    """Tests for the _apply_transform function."""

    @pytest.mark.parametrize(
        ("text", "transform", "date_format", "expected"),
        [
            pytest.param(
                "  hello  ",
                OcrTemplateZone.TransformType.STRIP,
                "",
                "hello",
                id="strip",
            ),
            pytest.param(
                "hello world",
                OcrTemplateZone.TransformType.UPPERCASE,
                "",
                "HELLO WORLD",
                id="uppercase",
            ),
            pytest.param(
                "HELLO WORLD",
                OcrTemplateZone.TransformType.LOWERCASE,
                "",
                "hello world",
                id="lowercase",
            ),
            pytest.param(
                "Invoice 2026-001",
                OcrTemplateZone.TransformType.NUMERIC,
                "",
                "2026-001",
                id="numeric-basic",
            ),
            pytest.param(
                "\u20ac1,234.56",
                OcrTemplateZone.TransformType.NUMERIC,
                "",
                "1,234.56",
                id="numeric-with-currency",
            ),
            pytest.param(
                "a-b.c",
                OcrTemplateZone.TransformType.NUMERIC,
                "",
                "",
                id="numeric-punctuation-only-is-empty",
            ),
            pytest.param(
                "13.04.2026",
                OcrTemplateZone.TransformType.DATE,
                "%d.%m.%Y",
                "2026-04-13",
                id="date-with-format-dotted",
            ),
            pytest.param(
                "not a date",
                OcrTemplateZone.TransformType.DATE,
                "",
                "",
                id="date-not-a-date-is-empty",
            ),
            pytest.param(
                "   ",
                OcrTemplateZone.TransformType.STRIP,
                "",
                "",
                id="whitespace-only",
            ),
            pytest.param(
                " -- Account #123. -- ",
                OcrTemplateZone.TransformType.STRIP_PUNCTUATION,
                "",
                "Account #123",
                id="strip-punctuation",
            ),
        ],
    )
    def test_apply_transform(
        self,
        text: str,
        transform: OcrTemplateZone.TransformType,
        date_format: str,
        expected: str,
    ) -> None:
        """
        GIVEN:
            - Extracted text, a transform name and an optional date format
            - A zone reading English
        WHEN:
            - The transform is applied
        THEN:
            - The transformed text matches the expected result
        """
        rules = _date_rules("eng", date_format)
        assert _apply_transform(text, transform, rules) == expected

    def test_dateparser_error_gives_empty_text(self, mocker: MockerFixture) -> None:
        """
        GIVEN:
            - dateparser raises OverflowError for the input
        WHEN:
            - A date transform is applied
        THEN:
            - An empty string is returned
        """
        mocker.patch("dateparser.parse", side_effect=OverflowError)
        assert (
            _apply_transform(
                "unparsable",
                OcrTemplateZone.TransformType.DATE,
                _date_rules("eng"),
            )
            == ""
        )


class TestZoneLanguage:
    """Tests for mapping the OCR language to a dateparser language."""

    @pytest.mark.parametrize(
        ("ocr_language", "expected"),
        [
            pytest.param("deu", "de", id="single-language"),
            pytest.param("deu+eng", "de", id="first-of-several-languages"),
            pytest.param("aze_Cyrl", "az", id="script-suffix-is-dropped"),
            pytest.param("xyz", None, id="unmapped-language-is-none"),
        ],
    )
    def test_zone_language(self, ocr_language: str, expected: str | None) -> None:
        """
        GIVEN:
            - A tesseract language code, possibly several or with a script
        WHEN:
            - The zone language is derived
        THEN:
            - The first language is mapped, or None when it is unknown
        """
        assert _zone_language(ocr_language) == expected


class TestParseDate:
    """Tests for the zone date parser."""

    @pytest.mark.parametrize(
        ("text", "ocr_language", "expected"),
        [
            pytest.param("12.05.2024", "deu", date(2024, 5, 12), id="german-numeric"),
            pytest.param(
                "June 8, 2026",
                "eng",
                date(2026, 6, 8),
                id="english-month-name",
            ),
            pytest.param(
                "12. Mai 2024",
                "deu",
                date(2024, 5, 12),
                id="german-month-name",
            ),
            pytest.param(
                "01.01.2999",
                "deu",
                date(2999, 1, 1),
                id="future-date-allowed",
            ),
        ],
    )
    def test_dates_are_read_in_the_zone_language(
        self,
        settings: SettingsWrapper,
        text: str,
        ocr_language: str,
        expected: date,
    ) -> None:
        """
        GIVEN:
            - A date written in the convention of the zone's language
            - The default day-first date order
        WHEN:
            - The date is parsed
        THEN:
            - Month names are read in the zone's language
        """
        settings.DATE_ORDER = "DMY"
        assert _parse_date(text, _date_rules(ocr_language)) == expected

    @pytest.mark.parametrize(
        ("date_order", "expected"),
        [
            pytest.param("DMY", date(2024, 5, 12), id="day-first"),
            pytest.param("MDY", date(2024, 12, 5), id="month-first"),
        ],
    )
    @pytest.mark.parametrize(
        "ocr_language",
        [
            pytest.param("eng", id="english"),
            pytest.param("deu", id="german"),
            pytest.param("xyz", id="unmapped-language"),
        ],
    )
    def test_configured_date_order_decides_numeric_dates(
        self,
        settings: SettingsWrapper,
        ocr_language: str,
        date_order: str,
        expected: date,
    ) -> None:
        """
        GIVEN:
            - A zone in any language
            - A configured PAPERLESS_DATE_ORDER
        WHEN:
            - An ambiguous numeric date is parsed
        THEN:
            - The configured date order decides the result, not the language
        """
        settings.DATE_ORDER = date_order
        assert _parse_date("12.05.2024", _date_rules(ocr_language)) == expected

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("now", id="now"),
            pytest.param("in 2 days", id="relative-offset"),
            pytest.param("March", id="month-only"),
            pytest.param("2024", id="year-only"),
            pytest.param("5", id="day-only"),
            pytest.param("not a date", id="words"),
        ],
    )
    @pytest.mark.parametrize(
        "ocr_language",
        [
            pytest.param("eng", id="mapped-language"),
            pytest.param("xyz", id="unmapped-language"),
        ],
    )
    def test_non_dates_are_rejected(self, text: str, ocr_language: str) -> None:
        """
        GIVEN:
            - Text that is not a complete calendar date
        WHEN:
            - The date is parsed
        THEN:
            - No date is returned
        """
        assert _parse_date(text, _date_rules(ocr_language)) is None

    @pytest.mark.parametrize(
        ("text", "ocr_language", "expected"),
        [
            pytest.param(
                "Datum: 13.04.2026",
                "deu",
                date(2026, 4, 13),
                id="german-label-colon",
            ),
            pytest.param(
                "Invoice date 13/05/2024",
                "eng",
                date(2024, 5, 13),
                id="english-label-numeric",
            ),
            pytest.param(
                "Date: 13 April 2026",
                "eng",
                date(2026, 4, 13),
                id="english-label-month-name",
            ),
            pytest.param(
                "Rechnung 2024-001 vom 12.05.2024",
                "deu",
                date(2024, 5, 12),
                id="german-label-before-invoice-number",
            ),
            pytest.param(
                "Lieferdatum: 12. Mai 2024",
                "deu",
                date(2024, 5, 12),
                id="german-label-month-name",
            ),
            pytest.param(
                "Due: June 8, 2026",
                "eng",
                date(2026, 6, 8),
                id="english-label-month-name-first",
            ),
            pytest.param(
                "Payment due by Aug. 8th, 2026",
                "eng",
                date(2026, 8, 8),
                id="english-label-month-name-first-ordinal",
            ),
        ],
    )
    def test_labelled_text_yields_the_date_after_the_label(
        self,
        text: str,
        ocr_language: str,
        expected: date,
    ) -> None:
        """
        GIVEN:
            - OCR text with a label before a date
        WHEN:
            - The date is parsed
        THEN:
            - The date after the label is returned
        """
        assert _parse_date(text, _date_rules(ocr_language)) == expected

    @pytest.mark.parametrize(
        ("text", "ocr_language"),
        [
            pytest.param(
                "Total 5",
                "eng",
                id="single-number-after-label",
            ),
            pytest.param(
                "Total 5 items 2024",
                "eng",
                id="number-run-without-month",
            ),
            pytest.param(
                "Invoice 12.5",
                "eng",
                id="partial-numeric-date",
            ),
            pytest.param(
                "Invoice #2024 from 5 May",
                "eng",
                id="year-token-before-day-month",
            ),
            pytest.param(
                "Version 1.2.34",
                "deu",
                id="version-number-with-two-digit-tail",
            ),
            pytest.param(
                "Total 8, 2026",
                "eng",
                id="word-day-year-without-month",
            ),
        ],
    )
    def test_label_like_numbers_without_a_complete_date_are_rejected(
        self,
        text: str,
        ocr_language: str,
    ) -> None:
        """
        GIVEN:
            - OCR text with a label and numbers that do not form a complete date
        WHEN:
            - The date is parsed
        THEN:
            - No date is returned
        """
        assert _parse_date(text, _date_rules(ocr_language)) is None

    @pytest.mark.parametrize(
        ("text", "date_format", "expected"),
        [
            pytest.param(
                "12.05.2024",
                "%m.%d.%Y",
                date(2024, 12, 5),
                id="format-overrides-locale-order",
            ),
            pytest.param(
                "12.05.2024",
                "%Y/%m/%d",
                date(2024, 5, 12),
                id="invalid-format-falls-back",
            ),
        ],
    )
    def test_date_format_is_tried_first(
        self,
        text: str,
        date_format: str,
        expected: date,
    ) -> None:
        """
        GIVEN:
            - A German zone with a date format
        WHEN:
            - A date is parsed
        THEN:
            - A matching format is used, otherwise parsing falls back to the locale
        """
        assert _parse_date(text, _date_rules("deu", date_format)) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("Due 2024-05-06.", date(2024, 5, 6), id="iso-inside-text"),
            pytest.param(
                "2024-13-45 and 2024-05-06",
                date(2024, 5, 6),
                id="invalid-match-is-skipped",
            ),
        ],
    )
    def test_iso_dates_are_found_inside_text(self, text: str, expected: date) -> None:
        """
        GIVEN:
            - Text containing an ISO date, or an invalid ISO-like date before one
        WHEN:
            - The date is parsed
        THEN:
            - The valid ISO date is returned, trying every match
        """
        assert _parse_date(text, _date_rules("eng")) == expected

    @pytest.mark.parametrize(
        ("text", "ocr_language", "date_order"),
        [
            pytest.param(
                "2026/04/13",
                "xyz",
                "DMY",
                id="slashed-unmapped-language-day-first",
            ),
            pytest.param(
                "2026.04.13",
                "xyz",
                "MDY",
                id="dotted-unmapped-language-month-first",
            ),
            pytest.param("2026-04-13", "deu", "DMY", id="dashed-mapped-language"),
            pytest.param(
                "2026-04-13",
                "xyz",
                "MDY",
                id="dashed-unmapped-language-month-first",
            ),
        ],
    )
    def test_year_first_dates_ignore_the_date_order(
        self,
        settings: SettingsWrapper,
        text: str,
        ocr_language: str,
        date_order: str,
    ) -> None:
        """
        GIVEN:
            - A year-first date separated by a dash, slash or dot
            - A mapped or unmapped zone language and a configured date order
        WHEN:
            - The date is parsed
        THEN:
            - The date is read as year, month, day regardless of the order
        """
        settings.DATE_ORDER = date_order
        assert _parse_date(text, _date_rules(ocr_language)) == date(2026, 4, 13)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("1.2026/04/133", id="digit-after"),
            pytest.param("12026/04/13", id="digit-before"),
            pytest.param("2026/13/45", id="invalid-month"),
        ],
    )
    def test_year_first_dates_are_anchored_and_validated(self, text: str) -> None:
        """
        GIVEN:
            - Year-first looking text that is part of longer digits or invalid
        WHEN:
            - The date is parsed
        THEN:
            - No date is returned
        """
        assert _parse_date(text, _date_rules("xyz")) is None

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("1899-12-31", id="iso"),
            pytest.param("31.12.1899", id="locale-numeric"),
        ],
    )
    def test_years_before_1900_are_rejected(self, text: str) -> None:
        """
        GIVEN:
            - A valid calendar date before the year 1900
        WHEN:
            - The date is parsed
        THEN:
            - No date is returned
        """
        assert _parse_date(text, _date_rules("deu")) is None

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("1900-01-01", date(1900, 1, 1), id="iso"),
            pytest.param("01.01.1900", date(1900, 1, 1), id="locale-numeric"),
        ],
    )
    def test_year_1900_is_accepted(self, text: str, expected: date) -> None:
        """
        GIVEN:
            - A valid calendar date in the year 1900, the earliest accepted year
        WHEN:
            - The date is parsed
        THEN:
            - The date is returned
        """
        assert _parse_date(text, _date_rules("deu")) == expected


@pytest.mark.django_db
class TestPrepareFieldUpdate:
    """Tests for converting extracted values into field updates."""

    @pytest.mark.parametrize(
        ("length", "warns"),
        [
            pytest.param(128, False, id="at-the-limit"),
            pytest.param(129, True, id="over-the-limit"),
        ],
    )
    def test_title_is_cut_to_128_characters_with_a_warning(
        self,
        caplog: pytest.LogCaptureFixture,
        length: int,
        *,
        warns: bool,
    ) -> None:
        """
        GIVEN:
            - A title target and text extracted from a zone at or over 128 characters
        WHEN:
            - A field update is prepared for it
        THEN:
            - At most the first 128 characters are kept
            - A warning is logged only when the text was cut
        """
        zone = OcrTemplateZoneFactory(name="Heading")
        target = OcrTemplateTarget(target=OcrTemplateTarget.TargetType.TITLE)

        with caplog.at_level(logging.WARNING, logger="paperless.zone_ocr"):
            update = _prepare_target_update(target, "x" * length, zone)

        assert update is not None
        assert update.value == "x" * 128
        assert any("Heading" in message for message in caplog.messages) is warns

    @pytest.mark.parametrize(
        ("ocr_language", "expected"),
        [
            pytest.param("deu", 1234, id="german-reads-dot-as-thousands"),
            pytest.param("eng", None, id="english-reads-dot-as-fraction"),
        ],
    )
    def test_int_field_uses_the_zone_language_for_numbers(
        self,
        ocr_language: str,
        expected: int | None,
    ) -> None:
        """
        GIVEN:
            - An integer custom field target and a zone with a given OCR language
        WHEN:
            - A field update is prepared for the text "1.234"
        THEN:
            - A German zone reads 1234, while an English zone reads a fraction
              and produces no update
        """
        field = CustomFieldFactory(data_type=CustomField.FieldDataType.INT)
        zone = OcrTemplateZoneFactory(ocr_language=ocr_language)
        target = OcrTemplateTarget(
            target=OcrTemplateTarget.TargetType.CUSTOM_FIELD,
            custom_field=field,
        )

        update = _prepare_target_update(target, "1.234", zone)

        assert (update.value if update else None) == expected

    @pytest.mark.parametrize(
        ("data_type", "text", "expected"),
        [
            pytest.param(
                CustomField.FieldDataType.STRING,
                "x" * 128,
                "x" * 128,
                id="string-at-the-limit",
            ),
            pytest.param(
                CustomField.FieldDataType.STRING,
                "x" * 129,
                None,
                id="string-over-the-limit",
            ),
            pytest.param(
                CustomField.FieldDataType.URL,
                "https://example.com/" + "a" * 150,
                "https://example.com/" + "a" * 150,
                id="url-longer-than-128",
            ),
        ],
    )
    def test_text_values_are_kept_whole_or_rejected(
        self,
        data_type: CustomField.FieldDataType,
        text: str,
        expected: str | None,
    ) -> None:
        """
        GIVEN:
            - A string or URL custom field target
        WHEN:
            - A field update is prepared for text within or beyond the field's
              limits
        THEN:
            - Valid text is kept whole and invalid or too long text produces no
              update, never a truncated value
        """
        field = CustomFieldFactory(data_type=data_type)
        zone = OcrTemplateZoneFactory()
        target = OcrTemplateTarget(
            target=OcrTemplateTarget.TargetType.CUSTOM_FIELD,
            custom_field=field,
        )

        update = _prepare_target_update(target, text, zone)

        assert (update.value if update else None) == expected

    @pytest.mark.parametrize(
        "target_type",
        [
            pytest.param(OcrTemplateTarget.TargetType.CREATED, id="created"),
            pytest.param(OcrTemplateTarget.TargetType.CUSTOM_FIELD, id="date-field"),
        ],
    )
    @pytest.mark.parametrize(
        ("ocr_language", "date_format", "text", "expected"),
        [
            pytest.param("deu", "", "12.05.2024", date(2024, 5, 12), id="german-order"),
            pytest.param(
                "deu",
                "%m.%d.%Y",
                "12.05.2024",
                date(2024, 12, 5),
                id="zone-date-format",
            ),
        ],
    )
    def test_date_targets_parse_alike(
        self,
        target_type: str,
        ocr_language: str,
        date_format: str,
        text: str,
        expected: date | None,
    ) -> None:
        """
        GIVEN:
            - A target for the created date or a date custom field
            - A zone with an OCR language and optionally a date format
        WHEN:
            - A field update is prepared for non-ISO date text
        THEN:
            - Both targets read the text the same way, honoring the zone's
              language and date format
        """
        field = (
            CustomFieldFactory(data_type=CustomField.FieldDataType.DATE)
            if target_type == OcrTemplateTarget.TargetType.CUSTOM_FIELD
            else None
        )
        zone = OcrTemplateZoneFactory(
            ocr_language=ocr_language,
            date_format=date_format,
        )
        target = OcrTemplateTarget(target=target_type, custom_field=field)

        update = _prepare_target_update(target, text, zone)

        assert (update.value if update else None) == expected


class TestNumberLocale:
    """Tests for deriving a number locale from the OCR language."""

    def test_unknown_language_falls_back_to_english(self) -> None:
        """
        GIVEN:
            - A tesseract language code with no known locale
        WHEN:
            - The number locale is derived
        THEN:
            - English is used
        """
        assert _number_locale("xyz") == Locale.parse("en")


class TestParseMonetary:
    """Tests for the _parse_monetary function."""

    @pytest.mark.parametrize(
        ("value", "locale", "expected"),
        [
            pytest.param("12.50", EN, "12.50", id="plain-amount"),
            pytest.param("12", EN, "12.00", id="whole-number-gets-two-decimals"),
            pytest.param("12.500", EN, "12.50", id="trailing-zero-is-fine"),
            pytest.param("USD 12.50", EN, "USD12.50", id="code-before-amount"),
            pytest.param("12,50 EUR", DE, "EUR12.50", id="code-after-amount"),
            pytest.param("USD12.50", EN, "USD12.50", id="code-attached-to-amount"),
            pytest.param("$12.50", EN, "USD12.50", id="dollar-symbol-en"),
            pytest.param("$12.50", FR, "12.50", id="dollar-symbol-fr-has-no-code"),
            pytest.param(
                "\N{EURO SIGN}12.50",
                EN,
                "EUR12.50",
                id="euro-symbol",
            ),
            pytest.param(
                "USD $12.50",
                EN,
                "USD12.50",
                id="code-wins-over-symbol",
            ),
            pytest.param("INV 12.50", EN, "12.50", id="non-currency-word-ignored"),
            pytest.param("usd 12.50", EN, "12.50", id="lowercase-code-ignored"),
            pytest.param("(12.50)", EN, "-12.50", id="parentheses-negative"),
            pytest.param("($12.50)", EN, "USD-12.50", id="parentheses-with-symbol"),
            pytest.param("(0.00)", EN, "0.00", id="parentheses-zero-not-negative"),
            pytest.param("(USD) 12.50", EN, "USD12.50", id="empty-parentheses-ignored"),
            pytest.param("USD -12.50", EN, "USD-12.50", id="code-with-negative"),
            pytest.param("1,234.56", EN, "1234.56", id="grouped-amount"),
            pytest.param("USD 12.50 EUR", EN, None, id="two-codes"),
            pytest.param("$12.50 \N{EURO SIGN}", EN, None, id="two-symbols"),
            pytest.param("(-12.50)", EN, None, id="parentheses-and-minus"),
            pytest.param("12.345", EN, None, id="too-many-decimals"),
            pytest.param("12345678901.12", EN, None, id="more-than-12-digits"),
            pytest.param("9" * 30, EN, None, id="beyond-decimal-precision"),
            pytest.param("100 (19% VAT)", EN, None, id="digits-outside-parentheses"),
            pytest.param(
                "1\N{NARROW NO-BREAK SPACE}234,56 \N{EURO SIGN}",
                FR,
                "EUR1234.56",
                id="french-space-grouping",
            ),
            pytest.param("USD", EN, None, id="code-without-amount"),
        ],
    )
    def test_parse_monetary(
        self,
        value: str,
        locale: Locale,
        expected: str | None,
    ) -> None:
        """
        GIVEN:
            - OCR text containing an amount, maybe with a currency or parentheses
        WHEN:
            - The text is parsed as a monetary value
        THEN:
            - The amount has two decimals and a leading currency code if one was
              found, or None is returned when the text is not a valid value
        """
        assert _parse_monetary(value, locale) == expected


class TestParsedTextLength:
    """Tests for the length cap on text read as a number, amount or date."""

    @pytest.mark.parametrize(
        ("parse", "value", "expected"),
        [
            pytest.param(
                lambda text: _parse_number(text, EN),
                "12.50",
                Decimal("12.50"),
                id="number",
            ),
            pytest.param(
                lambda text: _parse_monetary(text, EN),
                "USD 12.50",
                "USD12.50",
                id="monetary",
            ),
        ],
    )
    def test_text_longer_than_the_cap_is_not_read(
        self,
        parse: Callable[[str], object],
        value: str,
        expected: object,
    ) -> None:
        """
        GIVEN:
            - A valid number or amount padded with spaces to exactly the length
              cap, and the same value padded one character past it
        WHEN:
            - Each text is parsed
        THEN:
            - The text at the cap is read and the longer text is not
        """
        at_cap = value.rjust(MAX_PARSED_TEXT_LENGTH)

        assert parse(at_cap) == expected
        assert parse(f" {at_cap}") is None

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param(
                "Datum: 13.04.2026 " + "x" * 300,
                date(2026, 4, 13),
                id="date-near-the-start",
            ),
            pytest.param(
                "x" * 300 + " Datum: 13.04.2026",
                None,
                id="date-past-the-cap",
            ),
            pytest.param(
                "x " * 118 + "xxxx Date 2026-04-131 more",
                None,
                id="token-split-by-the-cut",
            ),
            pytest.param(
                "x" * 246 + "2026-04-13" + "1" * 50,
                None,
                id="cut-inside-text-without-spaces",
            ),
            pytest.param(
                "x " * 118 + "xxxx Date 2026-04-13 more",
                date(2026, 4, 13),
                id="cut-on-a-space-keeps-the-last-word",
            ),
        ],
    )
    def test_long_text_is_searched_for_dates_up_to_the_cap(
        self,
        text: str,
        expected: date | None,
    ) -> None:
        """
        GIVEN:
            - Text longer than the cap with a date before it, after it, or with a
              non-date token that the cut would turn into a date
        WHEN:
            - The text is parsed as a date
        THEN:
            - Only whole words within the cap are searched
        """
        assert _parse_date(text, ENG_DATES) == expected


class TestConvertValue:
    """Tests for the _convert_value function."""

    @pytest.mark.parametrize(
        ("value", "data_type", "expected", "locale"),
        [
            pytest.param(
                "Hello",
                CustomField.FieldDataType.STRING,
                "Hello",
                EN,
                id="string",
            ),
            pytest.param(
                "https://example.com",
                CustomField.FieldDataType.URL,
                "https://example.com",
                EN,
                id="url",
            ),
            pytest.param(
                "x" * 500,
                CustomField.FieldDataType.LONG_TEXT,
                "x" * 500,
                EN,
                id="long-text",
            ),
            pytest.param("42", CustomField.FieldDataType.INT, 42, EN, id="int-simple"),
            pytest.param(
                "INV-123",
                CustomField.FieldDataType.INT,
                123,
                EN,
                id="int-with-noise",
            ),
            pytest.param(
                "-42",
                CustomField.FieldDataType.INT,
                -42,
                EN,
                id="int-negative",
            ),
            pytest.param(
                "\N{MINUS SIGN}5",
                CustomField.FieldDataType.INT,
                -5,
                EN,
                id="int-unicode-minus",
            ),
            pytest.param(
                "1,234",
                CustomField.FieldDataType.INT,
                1234,
                EN,
                id="int-comma-thousands",
            ),
            pytest.param(
                "1.234.567",
                CustomField.FieldDataType.INT,
                1234567,
                DE,
                id="int-dot-thousands",
            ),
            pytest.param(
                "12.00",
                CustomField.FieldDataType.INT,
                12,
                EN,
                id="int-zero-fraction",
            ),
            pytest.param(
                "1.234,00",
                CustomField.FieldDataType.INT,
                1234,
                DE,
                id="int-thousands-and-zero-fraction",
            ),
            pytest.param(
                "1234.00",
                CustomField.FieldDataType.INT,
                1234,
                EN,
                id="int-ungrouped-with-zero-fraction",
            ),
            pytest.param(
                "1.234",
                CustomField.FieldDataType.INT,
                1234,
                DE,
                id="int-dot-is-thousands-in-german",
            ),
            pytest.param(
                "1\N{NARROW NO-BREAK SPACE}234",
                CustomField.FieldDataType.INT,
                1234,
                FR,
                id="int-narrow-space-thousands-in-french",
            ),
            pytest.param(
                "2026-04-13",
                CustomField.FieldDataType.DATE,
                "2026-04-13",
                EN,
                id="date-iso",
            ),
            pytest.param(
                "1.234,56",
                CustomField.FieldDataType.MONETARY,
                "1234.56",
                DE,
                id="monetary-european",
            ),
            pytest.param(
                "-\u20ac12.50",
                CustomField.FieldDataType.MONETARY,
                "EUR-12.50",
                EN,
                id="monetary-sign-before-currency-symbol",
            ),
            pytest.param(
                "Total: -5",
                CustomField.FieldDataType.INT,
                -5,
                EN,
                id="int-sign-after-label",
            ),
            pytest.param(
                "\u20ac-12.50",
                CustomField.FieldDataType.FLOAT,
                -12.5,
                EN,
                id="float-sign-after-currency-symbol",
            ),
            pytest.param(
                "\u0661\u0662\u0663",
                CustomField.FieldDataType.INT,
                123,
                Locale.parse("ar"),
                id="int-arabic-indic-digits",
            ),
            pytest.param(
                "\u0661\u066c\u0662\u0663\u0664\u066b\u0665",
                CustomField.FieldDataType.FLOAT,
                1234.5,
                Locale.parse("ar"),
                id="float-arabic-separators",
            ),
            pytest.param(
                "1\N{RIGHT SINGLE QUOTATION MARK}234.56",
                CustomField.FieldDataType.FLOAT,
                1234.56,
                Locale.parse("de_CH"),
                id="float-apostrophe-group-in-swiss-german",
            ),
        ],
    )
    def test_converts_to_exact_value(
        self,
        value: str,
        data_type: CustomField.FieldDataType,
        expected: object,
        locale: Locale,
    ) -> None:
        """
        GIVEN:
            - An extracted string, a custom field data type and a number locale
        WHEN:
            - The value is converted
        THEN:
            - The converted value equals the expected value exactly
        """
        assert _convert_value(value, data_type, locale, ENG_DATES) == expected

    @pytest.mark.parametrize(
        ("value", "locale", "expected"),
        [
            pytest.param("1234.56", EN, 1234.56, id="float-simple"),
            pytest.param("1.234,56", DE, 1234.56, id="float-european-format"),
            pytest.param("1,234.56", EN, 1234.56, id="float-us-format"),
            pytest.param("1234,56", DE, 1234.56, id="float-comma-only"),
            pytest.param("1,234", DE, 1.234, id="float-comma-is-decimal-in-german"),
            pytest.param("1,234", EN, 1234.0, id="float-comma-is-thousands-in-english"),
            pytest.param("1 234,56", FR, 1234.56, id="float-plain-space-in-french"),
            pytest.param(
                "1\N{NARROW NO-BREAK SPACE}234,56",
                FR,
                1234.56,
                id="float-narrow-space-in-french",
            ),
            pytest.param(
                "\N{MINUS SIGN}1.5",
                EN,
                -1.5,
                id="float-unicode-minus",
            ),
        ],
    )
    def test_float_conversion(
        self,
        value: str,
        locale: Locale,
        expected: float,
    ) -> None:
        """
        GIVEN:
            - A numeric string in one of several decimal formats and a locale
        WHEN:
            - The value is converted to a FLOAT field value
        THEN:
            - The result is the expected float
        """
        assert (
            _convert_value(value, CustomField.FieldDataType.FLOAT, locale, ENG_DATES)
            == expected
        )

    @pytest.mark.parametrize(
        ("value", "data_type", "locale"),
        [
            pytest.param(
                "abc",
                CustomField.FieldDataType.INT,
                EN,
                id="int-empty-returns-none",
            ),
            pytest.param(
                "-",
                CustomField.FieldDataType.INT,
                EN,
                id="int-only-dash-returns-none",
            ),
            pytest.param(
                "12.50",
                CustomField.FieldDataType.INT,
                EN,
                id="int-fraction-returns-none",
            ),
            pytest.param(
                "1..2",
                CustomField.FieldDataType.INT,
                EN,
                id="int-empty-group-returns-none",
            ),
            pytest.param(
                "5-3",
                CustomField.FieldDataType.INT,
                EN,
                id="int-inner-dash-returns-none",
            ),
            pytest.param(
                "1,234.567",
                CustomField.FieldDataType.INT,
                EN,
                id="int-thousands-and-fraction-returns-none",
            ),
            pytest.param(
                "abc",
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-empty-returns-none",
            ),
            pytest.param(
                ",",
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-only-separator-returns-none",
            ),
            pytest.param(
                "not a date",
                CustomField.FieldDataType.DATE,
                EN,
                id="date-invalid-returns-none",
            ),
            pytest.param(
                "maybe",
                CustomField.FieldDataType.BOOL,
                EN,
                id="bool-unknown-returns-none",
            ),
            pytest.param(
                "test",
                CustomField.FieldDataType.DOCUMENTLINK,
                EN,
                id="unsupported-type-documentlink-returns-none",
            ),
            pytest.param(
                "test",
                CustomField.FieldDataType.SELECT,
                EN,
                id="unsupported-type-select-returns-none",
            ),
            pytest.param(
                "",
                CustomField.FieldDataType.STRING,
                EN,
                id="empty-string-returns-none",
            ),
            pytest.param(
                "9" * 400,
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-overflow-is-not-stored-as-infinity",
            ),
            pytest.param(
                "1.234",
                CustomField.FieldDataType.INT,
                EN,
                id="int-german-thousands-is-a-fraction-in-english",
            ),
            pytest.param(
                "12.50",
                CustomField.FieldDataType.INT,
                DE,
                id="int-english-decimal-is-malformed-in-german",
            ),
            pytest.param(
                "1.234.567",
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-multiple-dots-in-english",
            ),
            pytest.param(
                "--12",
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-double-leading-dash",
            ),
            pytest.param(
                "12-34",
                CustomField.FieldDataType.FLOAT,
                EN,
                id="float-embedded-dash",
            ),
        ],
    )
    def test_returns_none(
        self,
        value: str,
        data_type: CustomField.FieldDataType,
        locale: Locale,
    ) -> None:
        """
        GIVEN:
            - A value that cannot be converted to the given data type in a locale
        WHEN:
            - The value is converted
        THEN:
            - None is returned
        """
        assert _convert_value(value, data_type, locale, ENG_DATES) is None

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param("true", id="true"),
            pytest.param("True", id="true-titlecase"),
            pytest.param("yes", id="yes"),
            pytest.param("1", id="one"),
            pytest.param("ja", id="ja"),
            pytest.param("x", id="x-lowercase"),
        ],
    )
    def test_bool_true(self, value: str) -> None:
        """
        GIVEN:
            - A string that represents a true boolean
        WHEN:
            - The value is converted to a BOOL field value
        THEN:
            - The result is True
        """
        assert (
            _convert_value(value, CustomField.FieldDataType.BOOL, EN, ENG_DATES) is True
        )

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param("false", id="false"),
            pytest.param("no", id="no"),
            pytest.param("0", id="zero"),
            pytest.param("nein", id="nein"),
        ],
    )
    def test_bool_false(self, value: str) -> None:
        """
        GIVEN:
            - A string that represents a false boolean
        WHEN:
            - The value is converted to a BOOL field value
        THEN:
            - The result is False
        """
        assert (
            _convert_value(value, CustomField.FieldDataType.BOOL, EN, ENG_DATES)
            is False
        )


class TestRenderPages:
    """Tests for _render_pages."""

    @pytest.fixture
    def pdf(self, tmp_path: Path) -> Path:
        pdf = tmp_path / "document.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        return pdf

    @pytest.fixture
    def mock_rasterize(self, mocker: MockerFixture) -> MagicMock:
        def render(in_path: Path, out_stem: Path, **kwargs: Any) -> Path:
            out_path = out_stem.with_suffix(".pgm")
            out_path.write_bytes(b"rendered")
            return out_path

        return mocker.patch(
            "documents.zone_ocr.rasterize_pdf_page",
            side_effect=render,
        )

    def test_renders_requested_pages_in_order_and_skips_out_of_range(
        self,
        pdf: Path,
        tmp_path: Path,
        mock_rasterize: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A 3 page PDF and requested pages including out of range indexes
        WHEN:
            - The pages are rendered
        THEN:
            - Only the in range pages are rendered, in order, as 1-based pages
              as uncompressed grayscale images at 300 DPI with a 60 second
              timeout
        """
        pages = _render_pages(pdf, {0, 2, 3}, tmp_path, 3, is_image=False)

        assert list(pages) == [0, 2]
        assert mock_rasterize.call_count == 2
        for page, call in zip([1, 3], mock_rasterize.call_args_list, strict=True):
            assert call.args[0] == pdf
            assert call.args[1].suffix == ""
            assert call.kwargs == {
                "dpi": 300,
                "image_format": PageImageFormat.PGM,
                "page": page,
                "timeout": 60,
            }

    def test_missing_render_output_is_not_a_page(
        self,
        pdf: Path,
        tmp_path: Path,
        mock_rasterize: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A renderer that produces no output file
        WHEN:
            - A page is rendered
        THEN:
            - No pages are returned
        """
        mock_rasterize.side_effect = None
        mock_rasterize.return_value = tmp_path / "never-written.pgm"

        assert _render_pages(pdf, {0}, tmp_path, None, is_image=False) == {}

    def test_render_failure_does_not_prevent_other_pages(
        self,
        pdf: Path,
        tmp_path: Path,
        mock_rasterize: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A renderer that fails for the first page only
        WHEN:
            - Two pages are rendered
        THEN:
            - The failing page is skipped and the other page is still rendered
        """

        def render(in_path: Path, out_stem: Path, *, page: int, **kwargs: Any) -> Path:
            if page == 1:
                raise ParseError("pdftoppm failed at ['pdftoppm']")
            out_path = out_stem.with_suffix(".pgm")
            out_path.write_bytes(b"rendered")
            return out_path

        mock_rasterize.side_effect = render

        assert list(_render_pages(pdf, {0, 1}, tmp_path, 2, is_image=False)) == [1]

    def test_image_is_used_directly_only_for_first_page(
        self,
        tmp_path: Path,
        mock_rasterize: MagicMock,
    ) -> None:
        """
        GIVEN:
            - A single image file
        WHEN:
            - The first page, then the second page, is requested
        THEN:
            - The image itself is returned for the first page only
            - The renderer is never run
        """
        image_path = tmp_path / "image.png"
        with Image.new("RGB", (10, 10)) as image:
            image.save(image_path)
        assert _render_pages(image_path, {0}, tmp_path, 1, is_image=True) == {
            0: image_path,
        }
        assert _render_pages(image_path, {1}, tmp_path, 1, is_image=True) == {}
        mock_rasterize.assert_not_called()


class TestResolveZoneSource:
    """Tests for resolve_zone_source."""

    @pytest.fixture
    def source(self, tmp_path: Path) -> Path:
        path = tmp_path / "source.png"
        path.touch()
        return path

    @pytest.fixture
    def archive(self, tmp_path: Path) -> Path:
        path = tmp_path / "archive.pdf"
        path.touch()
        return path

    def test_returns_none_when_no_files_exist(self, mocker: MockerFixture) -> None:
        """
        GIVEN:
            - A document with no archive version and a missing source file
        WHEN:
            - The zone source is resolved
        THEN:
            - None is returned
        """
        document = mocker.MagicMock(
            has_archive_version=False,
            source_path=Path("/nonexistent/source.pdf"),
        )

        assert resolve_zone_source(document) is None

    def test_prefers_archive_and_never_treats_it_as_an_image(
        self,
        mocker: MockerFixture,
        source: Path,
        archive: Path,
    ) -> None:
        """
        GIVEN:
            - A document with an image original and an existing archive
        WHEN:
            - The zone source is resolved
        THEN:
            - The archive is returned and is not an image
        """
        document = mocker.MagicMock(
            has_archive_version=True,
            archive_path=archive,
            source_path=source,
            mime_type="image/png",
        )

        assert resolve_zone_source(document) == ZoneSourceFile(
            path=archive,
            is_image=False,
        )

    @pytest.mark.parametrize(
        ("mime_type", "expected_is_image"),
        [
            pytest.param("image/png", True, id="image"),
            pytest.param("application/pdf", False, id="pdf"),
        ],
    )
    def test_uses_source_with_image_flag_from_mime_type(
        self,
        mocker: MockerFixture,
        source: Path,
        mime_type: str,
        *,
        expected_is_image: bool,
    ) -> None:
        """
        GIVEN:
            - A document without an archive version
        WHEN:
            - The zone source is resolved
        THEN:
            - The source file is returned, flagged as an image only for image
              mime types
        """
        document = mocker.MagicMock(
            has_archive_version=False,
            source_path=source,
            mime_type=mime_type,
        )

        assert resolve_zone_source(document) == ZoneSourceFile(
            path=source,
            is_image=expected_is_image,
        )

    def test_falls_back_to_source_when_archive_is_missing_on_disk(
        self,
        mocker: MockerFixture,
        source: Path,
        archive: Path,
    ) -> None:
        """
        GIVEN:
            - A document flagged as having an archive whose file was removed
        WHEN:
            - The zone source is resolved
        THEN:
            - The source file is returned
        """
        archive.unlink()
        document = mocker.MagicMock(
            has_archive_version=True,
            archive_path=archive,
            source_path=source,
            mime_type="image/png",
        )

        assert resolve_zone_source(document) == ZoneSourceFile(
            path=source,
            is_image=True,
        )


class TestResolvePageIdx:
    """Tests for _resolve_page_idx."""

    @pytest.mark.parametrize(
        ("page_value", "page_count", "expected"),
        [
            pytest.param(None, 4, 0, id="blank-first-page"),
            pytest.param(3, 4, 2, id="page-3"),
            pytest.param(-1, 4, 3, id="last-page-with-count"),
            pytest.param(-1, None, None, id="last-page-count-unknown"),
            pytest.param(-1, 0, None, id="last-page-count-zero"),
        ],
    )
    def test_resolves_page_to_index(
        self,
        page_value: int | None,
        page_count: int | None,
        expected: int | None,
    ) -> None:
        """
        GIVEN:
            - A zone page value and a document page count
        WHEN:
            - The page is resolved to a 0-based index
        THEN:
            - Pages are 1-based, blank is the first page, and the last page
              without a known page count cannot be located
        """
        assert _resolve_page_idx(page_value, page_count) == expected


@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestRunZoneExtraction:
    """Tests for the full extraction pipeline."""

    @pytest.fixture
    def document(self) -> Document:
        return DocumentFactory(
            title="Test",
            content="test",
            mime_type="image/png",
        )

    @pytest.fixture
    def source(self, document: Document) -> Path:
        with Image.new("RGB", (200, 200), "white") as image:
            image.save(document.source_path, format="PNG")
        return document.source_path

    @pytest.fixture(autouse=True)
    def ocr_reads_text(self, mock_zone_ocr_run: MagicMock) -> None:
        mock_zone_ocr_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="extracted",
            stderr="",
        )

    def test_tells_the_planner_whether_the_file_is_an_image(
        self,
        mocker: MockerFixture,
        paperless_dirs: PaperlessDirs,
        template_with_zone: Callable[..., OcrTemplate],
    ) -> None:
        """
        GIVEN:
            - A stored document whose original file is an image
        WHEN:
            - Zone extraction runs for it
        THEN:
            - The planner is told the file is an image
        """
        document = DocumentFactory(mime_type="image/png", filename="original.bin")
        document.source_path.parent.mkdir(parents=True, exist_ok=True)
        document.source_path.write_bytes(b"original")
        plan = mocker.patch("documents.zone_ocr.plan_zone_extraction", return_value=[])
        mocker.patch("documents.zone_ocr.apply_zone_plans", return_value=[])

        run_zone_extraction(document, templates=[template_with_zone("T")])

        assert plan.call_args.kwargs["is_image"] is True

    @pytest.fixture
    def template_with_zone(self) -> Callable[..., OcrTemplate]:
        """Build a template with one title target, matching "test" by default."""

        def _make(name: str, **kwargs: Any) -> OcrTemplate:
            kwargs.setdefault("match", "test")
            template = OcrTemplateFactory(name=name, **kwargs)
            make_filled_target(template, "Title")
            return template

        return _make

    def test_returns_nothing_without_applicable_templates(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A document that no template matches
        WHEN:
            - Zone extraction runs without explicit templates
        THEN:
            - No results are returned, nothing is planned and no text is read
        """
        plan = mocker.patch("documents.zone_ocr.plan_zone_extraction")

        assert run_zone_extraction(document) == []

        plan.assert_not_called()
        mock_zone_ocr_run.assert_not_called()

    def test_template_without_zones_or_targets_returns_nothing(
        self,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - An enabled matching template with no zones and no targets
        WHEN:
            - Zone extraction runs
        THEN:
            - No results are returned, no text is read and the title is unchanged
        """
        OcrTemplateFactory(
            name="Empty",
            match="test",
        )

        results = run_zone_extraction(document)

        assert results == []
        mock_zone_ocr_run.assert_not_called()
        document.refresh_from_db()
        assert document.title == "Test"

    def test_last_page_zone_without_page_count_is_missing_page(
        self,
        caplog: pytest.LogCaptureFixture,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A matching template with a last-page zone and a PDF document whose
              page count is unknown and cannot be read from the file
        WHEN:
            - Zone extraction runs
        THEN:
            - The zone is logged as missing_page, its target is incomplete, no text is read and the
              document is not changed
        """
        document.page_count = None
        document.mime_type = "application/pdf"
        document.save()
        document.source_path.write_bytes(b"not a pdf")
        template = OcrTemplateFactory(name="Matching", match="test")
        make_filled_target(template, "Last", page=-1)

        with caplog.at_level(logging.DEBUG, logger="paperless.zone_ocr"):
            results = run_zone_extraction(document, templates=[template])

        assert [(r.template, r.target, r.reason) for r in results] == [
            ("Matching", "Title", ZoneOcrReason.INCOMPLETE),
        ]
        assert "zone 'Last' failed: missing_page" in caplog.text
        mock_zone_ocr_run.assert_not_called()
        document.refresh_from_db()
        assert document.title == "Test"

    def test_last_page_zone_on_an_image_without_page_count_reads_the_image(
        self,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A matching template with a last-page title zone and an image
              document whose page count is unknown
        WHEN:
            - Zone extraction runs
        THEN:
            - The image is read as its only page and the title is written
        """
        document.page_count = None
        document.save()
        template = OcrTemplateFactory(name="Matching", match="test")
        make_filled_target(template, "Last", page=-1)

        results = run_zone_extraction(document, templates=[template])

        assert [r.reason for r in results] == [None]
        document.refresh_from_db()
        assert document.title == "extracted"

    def test_reports_missing_file_when_document_has_no_file(
        self,
        caplog: pytest.LogCaptureFixture,
        mock_zone_ocr_run: MagicMock,
        template_with_zone: Callable[..., OcrTemplate],
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A matching template and a document with no accessible file
        WHEN:
            - Zone extraction runs
        THEN:
            - Each zone is logged as missing_file, its target is incomplete and no text is read
        """
        template_with_zone("Matching", enabled=True)

        with caplog.at_level(logging.DEBUG, logger="paperless.zone_ocr"):
            results = run_zone_extraction(document)

        assert [(r.template, r.target, r.reason) for r in results] == [
            ("Matching", "Title", ZoneOcrReason.INCOMPLETE),
        ]
        assert "zone 'Title' failed: missing_file" in caplog.text
        mock_zone_ocr_run.assert_not_called()

    def test_processes_every_enabled_template(
        self,
        template_with_zone: Callable[..., OcrTemplate],
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - Several enabled matching templates, each with a title target
        WHEN:
            - Zone extraction runs
        THEN:
            - Each template reports exactly one result, and only the first
              template by name writes the shared title
        """
        template_names = ["Template 0", "Template 1", "Template 2"]
        for name in template_names:
            template_with_zone(name, enabled=True)

        results = run_zone_extraction(document)

        assert sorted((r.template, r.reason) for r in results) == [
            (name, None if index == 0 else ZoneOcrReason.SUPERSEDED)
            for index, name in enumerate(sorted(template_names))
        ]

    def test_one_zone_fills_several_fields(
        self,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A date zone used by a created target and by a title target
        WHEN:
            - Zone extraction runs
        THEN:
            - Both fields are written from a single OCR run of the zone
        """
        template = make_template("Statement")
        make_zone(template, "Date", value_type="date", ocr_language="deu")
        make_target(template, "created", '{{ zones["Date"] }}')
        make_target(
            template,
            "title",
            'Statement {{ zones["Date"]|datetime("%Y-%m") }}',
        )
        mock_zone_ocr_run.side_effect = ocr_outputs("13.04.2026")

        results = run_zone_extraction(document, templates=[template])

        assert [(r.target, r.value, r.reason) for r in results] == [
            ("Created", date(2026, 4, 13), None),
            ("Title", "Statement 2026-04", None),
        ]
        mock_zone_ocr_run.assert_called_once()
        document.refresh_from_db()
        assert document.created == date(2026, 4, 13)
        assert document.title == "Statement 2026-04"

    def test_static_target_without_zones(
        self,
        mocker: MockerFixture,
        mock_zone_ocr_run: MagicMock,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A template without zones and with a static title target
        WHEN:
            - Zone extraction runs
        THEN:
            - The title is written, nothing is rendered and no text is read
        """
        template = make_template("Static")
        make_target(template, "title", "Monthly Statement")
        render = mocker.patch("documents.zone_ocr._render_pages")

        results = run_zone_extraction(document, templates=[template])

        assert [r.reason for r in results] == [None]
        render.assert_not_called()
        mock_zone_ocr_run.assert_not_called()
        document.refresh_from_db()
        assert document.title == "Monthly Statement"

    def test_static_target_without_a_file(self) -> None:
        """
        GIVEN:
            - A template with one zone, a static title target and an ASN target
              using the zone
        WHEN:
            - Extraction is planned without a file
        THEN:
            - The zone reports the missing file, the ASN target is incomplete
              and the title is still updated
        """
        template = make_template("Static")
        make_target(template, "title", "Monthly Statement")
        make_filled_target(template, "Number", "asn")

        [plan] = plan_zone_extraction(
            None,
            None,
            [template],
            label="test",
            is_image=False,
        )

        assert [reading.reason for reading in plan.readings] == [
            ZoneOcrReason.MISSING_FILE,
        ]
        assert [(r.target, r.value, r.reason) for r in plan.results] == [
            ("Title", "Monthly Statement", None),
            ("ASN", None, ZoneOcrReason.INCOMPLETE),
        ]
        assert [(p.key, p.update.value) for p in plan.updates] == [
            ("title", "Monthly Statement"),
        ]

    def test_render_failure_is_logged_with_template_and_target(
        self,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """
        GIVEN:
            - A named template with a custom field target which fails to render
        WHEN:
            - Extraction is planned
        THEN:
            - One warning names the template and the custom field
        """
        template = make_template("Invoices")
        make_target(
            template,
            "custom_field",
            "{{ 1 / 0 }}",
            custom_field=CustomFieldFactory(name="Total"),
        )

        with caplog.at_level(logging.WARNING, logger="paperless.zone_ocr"):
            plan_zone_extraction(None, None, [template], label="test", is_image=False)

        (message,) = caplog.messages
        assert "Invoices" in message
        assert "Total" in message

    def test_broken_target_does_not_block_others(
        self,
        document: Document,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A template with an ASN target that uses an unknown zone and a
              working title target
        WHEN:
            - Zone extraction runs
        THEN:
            - The ASN target is reported as failed and the title is written
        """
        template = make_template("Broken")
        make_target(template, "asn", '{{ zones["Gone"] }}')
        make_filled_target(template, "Title")

        results = run_zone_extraction(document, templates=[template])

        assert [(r.target, r.reason) for r in results] == [
            ("ASN", ZoneOcrReason.TEMPLATE_FAILED),
            ("Title", None),
        ]
        document.refresh_from_db()
        assert document.title == "extracted"

    def test_zone_text_that_does_not_parse_fails_the_zone(
        self,
        mock_zone_ocr_run: MagicMock,
        source: Path,
    ) -> None:
        """
        GIVEN:
            - A number zone whose text holds no number
        WHEN:
            - Extraction is planned
        THEN:
            - The zone reading has no value and is reported as parse_failed
        """
        template = make_template("Number")
        make_zone(template, "Amount", value_type="number")
        mock_zone_ocr_run.side_effect = ocr_outputs("abc")

        [plan] = plan_zone_extraction(
            source,
            1,
            [template],
            label="test",
            is_image=True,
        )

        assert [(r.value, r.reason) for r in plan.readings] == [
            (None, ZoneOcrReason.PARSE_FAILED),
        ]


@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestRealZoneOcr:
    """End to end zone extraction using the real pdftoppm and tesseract."""

    @pytest.fixture
    def template(self) -> OcrTemplate:
        template = make_template("Whole page", match="test", source_height=100)
        OcrTemplateZoneFactory(
            template=template,
            name="Title",
            x=0,
            y=0,
            width=100,
            height=100,
            page=1,
        )
        make_target(template, "title", '{{ zones["Title"] }}')
        return template

    @pytest.mark.usefixtures("template")
    def test_pdf_page_is_rendered_and_read(
        self,
        simple_digital_pdf_file: Path,
    ) -> None:
        """
        GIVEN:
            - A one page PDF containing text
            - A template with a title zone covering the whole page
        WHEN:
            - Zone extraction runs without any mocks
        THEN:
            - The page text is read and written to the document title
        """
        document = DocumentFactory(
            title="Original",
            content="This is a test document.",
            mime_type="application/pdf",
            page_count=1,
        )
        shutil.copy(simple_digital_pdf_file, document.source_path)

        results = run_zone_extraction(document)

        assert [result.reason for result in results] == [None]
        document.refresh_from_db()
        assert "This is a test document" in document.title

    @pytest.mark.usefixtures("template")
    def test_image_is_read_without_rendering(self) -> None:
        """
        GIVEN:
            - An image containing text as the document's file
            - A template with a title zone covering the whole image
        WHEN:
            - Zone extraction runs without any mocks
        THEN:
            - The image text is read and written to the document title
        """
        document = DocumentFactory(
            title="Original",
            content="This is a test document.",
            mime_type="image/png",
            page_count=1,
        )
        shutil.copy(
            Path(__file__).parent / "samples" / "simple.png",
            document.source_path,
        )

        results = run_zone_extraction(document)

        assert [result.reason for result in results] == [None]
        document.refresh_from_db()
        assert "This is a test document" in document.title
