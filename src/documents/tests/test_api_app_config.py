import json
import os
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from rest_framework import status
from rest_framework.test import APITestCase

from paperless.config import AIConfig
from paperless.models import ApplicationConfiguration
from paperless.models import ColorConvertChoices
from paperless_testing.dirs import DirectoriesMixin
from paperless_testing.factories import UserFactory
from paperless_testing.http import read_streaming_response
from paperless_testing.permissions import grant_global


class TestApiAppConfig(DirectoriesMixin, APITestCase):
    ENDPOINT = "/api/config/"

    def setUp(self) -> None:
        super().setUp()

        user = UserFactory(username="temp_admin", superuser=True)
        self.client.force_authenticate(user=user)

    def test_api_read_config_requires_view_permission(self) -> None:
        for permissions in (
            (),
            ("change_applicationconfiguration",),
            ("view_document",),
        ):
            user = UserFactory()
            grant_global(user, *permissions)
            self.client.force_authenticate(user=user)

            for endpoint in (self.ENDPOINT, f"{self.ENDPOINT}1/"):
                for method in ("get", "head", "options"):
                    with self.subTest(
                        permissions=permissions,
                        endpoint=endpoint,
                        method=method,
                    ):
                        response = getattr(self.client, method)(endpoint)
                        self.assertEqual(
                            response.status_code,
                            status.HTTP_403_FORBIDDEN,
                        )

    def test_api_read_config_with_view_permission(self) -> None:
        user = UserFactory()
        grant_global(user, "view_applicationconfiguration")
        self.client.force_authenticate(user=user)

        for endpoint in (self.ENDPOINT, f"{self.ENDPOINT}1/"):
            for method in ("get", "head", "options"):
                with self.subTest(endpoint=endpoint, method=method):
                    response = getattr(self.client, method)(endpoint)
                    self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_api_view_config_permission_does_not_allow_writes(self) -> None:
        user = UserFactory()
        grant_global(user, "view_applicationconfiguration")
        self.client.force_authenticate(user=user)

        for method in ("put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(f"{self.ENDPOINT}1/")
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_api_change_config_permission_allows_updates(self) -> None:
        user = UserFactory()
        grant_global(user, "change_applicationconfiguration")
        self.client.force_authenticate(user=user)

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_title": "Updated title"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            ApplicationConfiguration.objects.get().app_title,
            "Updated title",
        )

    def test_api_get_config(self) -> None:
        """
        GIVEN:
            - API request to get app config
        WHEN:
            - API is called
        THEN:
            - Existing config
        """
        with patch.dict("os.environ", {}, clear=True):
            response = self.client.get(self.ENDPOINT, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.maxDiff = None

        self.assertDictEqual(
            response.data[0],
            {
                "id": 1,
                "externally_configured_variables": [],
                "output_type": None,
                "pages": None,
                "language": None,
                "mode": None,
                "archive_file_generation": None,
                "image_dpi": None,
                "unpaper_clean": None,
                "deskew": None,
                "rotate_pages": None,
                "rotate_pages_threshold": None,
                "max_image_pixels": None,
                "color_conversion_strategy": None,
                "user_args": None,
                "app_title": None,
                "app_logo": None,
                "barcodes_enabled": None,
                "barcode_enable_tiff_support": None,
                "barcode_string": None,
                "barcode_retain_split_pages": None,
                "barcode_enable_asn": None,
                "barcode_asn_prefix": None,
                "barcode_upscale": None,
                "barcode_dpi": None,
                "barcode_max_pages": None,
                "barcode_enable_tag": None,
                "barcode_tag_mapping": None,
                "barcode_tag_split": None,
                "barcode_store_values": None,
                "remote_ocr_engine": None,
                "remote_ocr_api_key": None,
                "remote_ocr_endpoint": None,
                "remote_ocr_mode": None,
                "ai_enabled": None,
                "llm_embedding_backend": None,
                "llm_embedding_model": None,
                "llm_embedding_api_key": None,
                "llm_embedding_endpoint": None,
                "llm_embedding_chunk_size": None,
                "llm_context_size": None,
                "llm_backend": None,
                "llm_model": None,
                "llm_api_key": None,
                "llm_endpoint": None,
                "llm_output_language": None,
                "llm_additional_instructions": None,
                "llm_chat_instructions": None,
                "llm_chat_context_chars": None,
                "llm_request_timeout": None,
            },
        )

    def test_api_get_config_reports_external_configuration_without_values(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "PAPERLESS_OCR_LANGUAGE": "eng",
                "PAPERLESS_REMOTE_OCR_API_KEY": "secret-value",
                "PAPERLESS_FUTURE_SETTING": "future-value",
                "UNRELATED_SETTING": "unrelated-value",
            },
            clear=True,
        ):
            response = self.client.get(self.ENDPOINT, format="json")

        self.assertCountEqual(
            response.data[0]["externally_configured_variables"],
            [
                "PAPERLESS_FUTURE_SETTING",
                "PAPERLESS_OCR_LANGUAGE",
                "PAPERLESS_REMOTE_OCR_API_KEY",
            ],
        )
        self.assertNotContains(response, "secret-value")
        self.assertNotContains(response, "future-value")
        self.assertNotContains(response, "UNRELATED_SETTING")

    def test_api_get_ui_settings_with_config(self) -> None:
        """
        GIVEN:
            - Existing config with app_title, app_logo specified
        WHEN:
            - API to retrieve uisettings is called
        THEN:
            - app_title and app_logo are included
        """
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.app_title = "Fancy New Title"
        config.app_logo = "/logo/example.jpg"
        config.save()
        response = self.client.get("/api/ui_settings/", format="json")
        self.assertDictEqual(
            response.data["settings"],
            {
                "app_title": config.app_title,
                "app_logo": config.app_logo,
            }
            | response.data["settings"],
        )

    def test_api_update_config(self) -> None:
        """
        GIVEN:
            - API request to update app config
        WHEN:
            - API is called
        THEN:
            - Correct HTTP response
            - Config is updated
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "color_conversion_strategy": ColorConvertChoices.RGB,
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        self.assertEqual(config.color_conversion_strategy, ColorConvertChoices.RGB)

    def test_api_update_config_empty_fields(self) -> None:
        """
        GIVEN:
            - API request to update app config with empty string for user_args JSONField and language field
        WHEN:
            - API is called
        THEN:
            - Correct HTTP response
            - user_args is set to None
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "user_args": "",
                    "language": "",
                    "barcode_tag_mapping": "",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        self.assertEqual(config.user_args, None)
        self.assertEqual(config.language, None)
        self.assertEqual(config.barcode_tag_mapping, None)

    def test_api_update_config_json_objects(self) -> None:
        """
        GIVEN:
            - API request to update app config with JSON objects for the
              user_args and barcode_tag_mapping JSONFields
        WHEN:
            - API is called
        THEN:
            - Correct HTTP response
            - Both objects are stored as sent
        """
        user_args = {"unpaper_args": "--pre-rotate 90", "jobs": 2}
        barcode_tag_mapping = {"TAG:(.*)": "\\g<1>", "ASN12.*": ""}
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "user_args": json.dumps(user_args),
                    "barcode_tag_mapping": json.dumps(barcode_tag_mapping),
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        self.assertEqual(config.user_args, user_args)
        self.assertEqual(config.barcode_tag_mapping, barcode_tag_mapping)

    def test_api_update_config_rejects_reserved_user_args(self) -> None:
        """
        GIVEN:
            - API request to update app config with user_args which set an
              argument the parser manages itself
        WHEN:
            - API is called
        THEN:
            - Request is rejected with a 400 naming the argument
            - Config is not updated
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps({"user_args": json.dumps({"sidecar": "/tmp/x.py"})}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sidecar", str(response.data["user_args"]))
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        self.assertIsNone(config.user_args)

    def test_api_update_config_rejects_invalid_json_objects(self) -> None:
        """
        GIVEN:
            - API request to update app config with a JSON-encoded value that
              is not an object for user_args or barcode_tag_mapping, or a
              barcode_tag_mapping with a non-string substitute
        WHEN:
            - API is called
        THEN:
            - Request is rejected with a 400 naming the problem
            - Config is not updated
        """
        not_objects = (True, 1, [1, 2, 3], "not a dict")
        cases = [
            (field, value, b"must be a JSON object")
            for field in ("user_args", "barcode_tag_mapping")
            for value in not_objects
        ]
        cases += [
            ("barcode_tag_mapping", {"TAG:(.*)": 5}, b"values must be strings"),
            ("barcode_tag_mapping", {"TAG:(.*)": None}, b"values must be strings"),
        ]
        for field, value, expected_message in cases:
            with self.subTest(field=field, value=value):
                response = self.client.patch(
                    f"{self.ENDPOINT}1/",
                    json.dumps({field: json.dumps(value)}),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(expected_message, response.content)
                config = ApplicationConfiguration.objects.first()
                assert config is not None
                self.assertIsNone(getattr(config, field))

    def test_api_replace_app_logo(self) -> None:
        """
        GIVEN:
            - Existing config with app_logo specified
        WHEN:
            - API to replace app_logo is called
        THEN:
            - old app_logo file is deleted
        """
        admin = UserFactory(username="admin", superuser=True)
        self.client.force_login(user=admin)
        response = self.client.get("/logo/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="simple.jpg",
                    content=(
                        Path(__file__).parent / "samples" / "simple.jpg"
                    ).read_bytes(),
                    content_type="image/jpeg",
                ),
            },
        )

        # Logo exists at /logo/simple.jpg
        response = self.client.get("/logo/simple.jpg")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("image/jpeg", response["Content-Type"])
        response.close()

        config = ApplicationConfiguration.objects.first()
        assert config is not None
        old_logo = config.app_logo
        self.assertTrue(Path(old_logo.path).exists())
        self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="simple.png",
                    content=(
                        Path(__file__).parent / "samples" / "simple.png"
                    ).read_bytes(),
                    content_type="image/png",
                ),
            },
        )
        self.assertFalse(Path(old_logo.path).exists())

    @override_settings(APP_LOGO="/logo/simple.jpg")
    def test_serve_app_logo_from_environment_setting(self) -> None:
        """
        GIVEN:
            - No uploaded app logo
            - PAPERLESS_APP_LOGO points to a file in the media logo directory
        WHEN:
            - The configured logo URL is requested
        THEN:
            - The environment-configured logo is served
        """
        logo = self.dirs.media_dir / "logo" / "simple.jpg"
        logo.parent.mkdir()
        expected_content = (
            Path(__file__).parent / "samples" / "simple.jpg"
        ).read_bytes()
        logo.write_bytes(expected_content)

        response = self.client.get("/logo/simple.jpg")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("image/jpeg", response["Content-Type"])
        self.assertEqual(read_streaming_response(response), expected_content)

    @override_settings(APP_LOGO="/logo/../outside-logo.jpg")
    def test_environment_app_logo_must_be_inside_logo_directory(self) -> None:
        """
        GIVEN:
            - PAPERLESS_APP_LOGO resolves outside the media logo directory
        WHEN:
            - The configured logo URL is requested
        THEN:
            - The file is not served
        """
        (self.dirs.media_dir / "outside-logo.jpg").write_bytes(b"not a logo")

        response = self.client.get("/logo/outside-logo.jpg")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_api_strips_exif_data_from_uploaded_logo(self) -> None:
        """
        GIVEN:
            - A JPEG logo upload containing EXIF metadata
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - Stored logo image has EXIF metadata removed
        """
        image = Image.new("RGB", (12, 12), "blue")
        exif = Image.Exif()
        exif[315] = "Paperless Test Author"

        logo = BytesIO()
        image.save(logo, format="JPEG", exif=exif)
        logo.seek(0)

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="logo-with-exif.jpg",
                    content=logo.getvalue(),
                    content_type="image/jpeg",
                ),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        config = ApplicationConfiguration.objects.first()
        assert config is not None
        with Image.open(config.app_logo.path) as stored_logo:
            stored_exif = stored_logo.getexif()

        self.assertEqual(len(stored_exif), 0)

    def test_api_strips_png_metadata_from_uploaded_logo(self) -> None:
        """
        GIVEN:
            - A PNG logo upload containing text metadata
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - Stored logo image has metadata removed
        """
        image = Image.new("RGB", (12, 12), "green")
        pnginfo = PngInfo()
        pnginfo.add_text("Author", "Paperless Test Author")

        logo = BytesIO()
        image.save(logo, format="PNG", pnginfo=pnginfo)
        logo.seek(0)

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="logo-with-metadata.png",
                    content=logo.getvalue(),
                    content_type="image/png",
                ),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        config = ApplicationConfiguration.objects.first()
        assert config is not None
        with Image.open(config.app_logo.path) as stored_logo:
            stored_text = stored_logo.text

        self.assertEqual(stored_text, {})

    def test_api_accepts_a_logo_too_large_to_hold_in_memory(self) -> None:
        """
        GIVEN:
            - A PNG logo larger than Django's in memory upload limit, which is
              stored in a temporary file while it is received
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - The upload is accepted and the stored logo is a valid image
        """
        # Random pixels do not compress, so this is a few megabytes as a PNG
        image = Image.frombytes("RGB", (1100, 1100), os.urandom(1100 * 1100 * 3))
        logo = BytesIO()
        image.save(logo, format="PNG")
        assert logo.getbuffer().nbytes > settings.FILE_UPLOAD_MAX_MEMORY_SIZE

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="large-logo.png",
                    content=logo.getvalue(),
                    content_type="image/png",
                ),
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        with Image.open(config.app_logo.path) as stored_logo:
            self.assertEqual(stored_logo.size, (1100, 1100))

    def test_api_accepts_valid_gif_logo(self) -> None:
        """
        GIVEN:
            - A valid GIF logo upload
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - Upload succeeds
        """
        image = Image.new("RGB", (12, 12), "red")

        logo = BytesIO()
        image.save(logo, format="GIF", comment=b"Paperless Test Comment")
        logo.seek(0)

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="logo.gif",
                    content=logo.getvalue(),
                    content_type="image/gif",
                ),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_api_rejects_invalid_raster_logo(self) -> None:
        """
        GIVEN:
            - A file named as a JPEG but containing non-image payload data
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - Upload is rejected with 400
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="not-an-image.jpg",
                    content=b"<script>alert('xss')</script>",
                    content_type="image/jpeg",
                ),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("invalid logo image", str(response.data).lower())

    @override_settings(MAX_IMAGE_PIXELS=100)
    def test_api_rejects_logo_exceeding_max_image_pixels(self) -> None:
        """
        GIVEN:
            - A raster logo larger than the configured MAX_IMAGE_PIXELS limit
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - Upload is rejected with 400
        """
        image = Image.new("RGB", (12, 12), "purple")
        logo = BytesIO()
        image.save(logo, format="PNG")
        logo.seek(0)

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {
                "app_logo": SimpleUploadedFile(
                    name="too-large.png",
                    content=logo.getvalue(),
                    content_type="image/png",
                ),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            "uploaded logo exceeds the maximum allowed image size",
            str(response.data).lower(),
        )

    def test_api_rejects_malicious_svg_logo(self) -> None:
        """
        GIVEN:
            - An SVG logo containing a <script> tag
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """
        malicious_svg = b"""<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">
                            <text x="10" y="20">Hello</text>
                            <script>alert('XSS')</script>
                            </svg>
                        """

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "malicious_script.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed svg tag", str(response.data).lower())

    def test_api_rejects_malicious_svg_with_style_javascript(self) -> None:
        """
        GIVEN:
            - An SVG logo containing javascript: in style attribute
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" style="background: url(javascript:alert('XSS'));" fill="red"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "malicious_style.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            "disallowed pattern in style attribute",
            str(response.data).lower(),
        )
        self.assertIn("style", str(response.data).lower())

    def test_api_rejects_svg_with_style_expression(self) -> None:
        """
        GIVEN:
            - An SVG logo containing CSS expression() in style
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" style="width: expression(alert('XSS'));" fill="blue"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "expression_style.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())

    def test_api_rejects_svg_with_style_cdata_javascript(self) -> None:
        """
        GIVEN:
            - An SVG logo with javascript: hidden in a CDATA style block
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <style><![CDATA[
            rect { background: url("javascript:alert('XSS')"); }
        ]]></style>
        <rect width="100" height="100" fill="purple"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "cdata_style.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())

    def test_api_rejects_svg_with_style_import(self) -> None:
        """
        GIVEN:
            - An SVG logo containing @import in style
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" style="@import url('http://evil.com/malicious.css');" fill="green"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "import_style.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())

    def test_api_accepts_valid_svg_with_safe_style(self) -> None:
        """
        GIVEN:
            - A valid SVG logo with safe style attributes
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is accepted with 200
        """

        safe_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" style="fill: #ff6b6b; stroke: #333; stroke-width: 2;"/>
        <circle cx="50" cy="50" r="30" style="fill: white; opacity: 0.8;"/>
    </svg>"""

        svg_file = BytesIO(safe_svg)
        svg_file.name = "safe_logo.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_api_accepts_valid_svg_with_safe_style_tag(self) -> None:
        """
        GIVEN:
            - A valid SVG logo with an embedded <style> tag
        WHEN:
            - Uploaded to app config
        THEN:
            - SVG is accepted with 200
        """

        safe_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <style>
            rect { fill: #ff6b6b; stroke: #333; stroke-width: 2; }
            circle { fill: white; opacity: 0.8; }
        </style>
        <rect width="100" height="100"/>
        <circle cx="50" cy="50" r="30"/>
    </svg>"""

        svg_file = BytesIO(safe_svg)
        svg_file.name = "safe_logo_with_style.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_api_rejects_svg_with_disallowed_attribute(self) -> None:
        """
        GIVEN:
            - An SVG with a disallowed attribute (onclick)
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" fill="red" onclick="alert('XSS')"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "onclick_attribute.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())
        self.assertIn("attribute", str(response.data).lower())

    def test_api_rejects_svg_with_disallowed_tag(self) -> None:
        """
        GIVEN:
            - An SVG with a disallowed tag (script)
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """

        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <script>alert('XSS')</script>
        <rect width="100" height="100" fill="blue"/>
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "script_tag.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())
        self.assertIn("tag", str(response.data).lower())

    def test_api_rejects_svg_with_javascript_href(self) -> None:
        """
        GIVEN:
            - An SVG with javascript: in href attribute
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """
        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <defs>
            <rect id="a" width="10" height="10" />
        </defs>
        <use href="javascript:alert('XSS')" />
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "javascript_href.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())
        self.assertIn("javascript", str(response.data).lower())

    def test_api_rejects_svg_with_javascript_xlink_href(self) -> None:
        """
        GIVEN:
            - An SVG with javascript: in xlink:href attribute
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """
        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">
        <use xlink:href="javascript:alert('XSS')" />
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "javascript_xlink_href.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("disallowed", str(response.data).lower())
        self.assertIn("javascript", str(response.data).lower())

    def test_api_rejects_svg_with_data_text_html_href(self) -> None:
        """
        GIVEN:
            - An SVG with data:text/html in href attribute
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
        """
        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
            <defs>
                <rect id="r" width="100" height="100" fill="purple"/>
            </defs>
            <use href="javascript:alert(1)" />
        </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "data_html_href.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        # This will now catch "Disallowed URI scheme"
        self.assertIn("disallowed", str(response.data).lower())

    def test_api_rejects_svg_with_unknown_namespace_attribute(self) -> None:
        """
        GIVEN:
            - An SVG with an attribute in an unknown/custom namespace
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400
            - Error message identifies the namespaced attribute as disallowed
        """

        # Define a custom namespace "my:hack" and try to use it
        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg"
         xmlns:hack="http://example.com/hack"
         viewBox="0 0 100 100">
        <rect width="100" height="100" hack:fill="red" />
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "unknown_namespace.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # The error message should show the full Clark notation (curly braces)
        # because the validator's 'else' block kept the raw lxml name.
        error_msg = str(response.data).lower()
        self.assertIn("disallowed svg attribute", error_msg)
        self.assertIn("{http://example.com/hack}fill", error_msg)

    def test_api_rejects_svg_with_external_http_href(self) -> None:
        """
        GIVEN:
            - An SVG with an external URI (http://) in a safe tag's href attribute.
        WHEN:
            - Uploaded via PATCH to app config
        THEN:
            - SVG is rejected with 400 because http:// is not a safe_prefix.
        """
        from io import BytesIO

        # http:// is not in dangerous_schemes, but it is not in safe_prefixes.
        malicious_svg = b"""<?xml version="1.0" encoding="UTF-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <use href="http://evil.com/logo.svg" />
    </svg>"""

        svg_file = BytesIO(malicious_svg)
        svg_file.name = "external_http_href.svg"

        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            {"app_logo": svg_file},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Check for the error message raised by the safe_prefixes check
        self.assertIn("uri scheme not allowed", str(response.data).lower())

    def test_create_not_allowed(self) -> None:
        """
        GIVEN:
            - API request to create a new app config
        WHEN:
            - API is called
        THEN:
            - Correct HTTP response
            - No new config is created
        """
        response = self.client.post(
            self.ENDPOINT,
            json.dumps(
                {
                    "output_type": "pdf",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(ApplicationConfiguration.objects.count(), 1)

    @override_settings(LLM_ADDITIONAL_INSTRUCTIONS="Use short titles.")
    def test_ai_instructions_override_and_reset(self) -> None:
        for value in ("Omit dates.\nInclude invoice numbers.", ""):
            response = self.client.patch(
                f"{self.ENDPOINT}1/",
                {"llm_additional_instructions": value},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(
                response.data["llm_additional_instructions"],
                value or None,
            )
            self.assertEqual(
                AIConfig().llm_additional_instructions,
                value or "Use short titles.",
            )

    @override_settings(LLM_CHAT_INSTRUCTIONS="Be brief.", LLM_CHAT_CONTEXT_CHARS=5000)
    def test_ai_chat_settings_override_and_reset(self) -> None:
        for instructions, budget in (("List amounts.", 20000), ("", None)):
            response = self.client.patch(
                f"{self.ENDPOINT}1/",
                {
                    "llm_chat_instructions": instructions,
                    "llm_chat_context_chars": budget,
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(
                response.data["llm_chat_instructions"],
                instructions or None,
            )
            self.assertEqual(response.data["llm_chat_context_chars"], budget)
            config = AIConfig()
            self.assertEqual(config.llm_chat_instructions, instructions or "Be brief.")
            self.assertEqual(config.llm_chat_context_chars, budget or 5000)

    def test_update_llm_embedding_api_key(self) -> None:
        """
        GIVEN:
            - Existing config with llm_embedding_api_key specified
        WHEN:
            - API to update llm_embedding_api_key is called with all *s
            - API to update llm_embedding_api_key is called with empty string
        THEN:
            - llm_embedding_api_key is unchanged
            - llm_embedding_api_key is set to None
        """
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.llm_embedding_api_key = "1234567890"
        config.save()

        # Test with all *
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_embedding_api_key": "*" * 32,
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.llm_embedding_api_key, "1234567890")
        # Test with empty string
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_embedding_api_key": "",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.llm_embedding_api_key, None)

    def test_update_llm_api_key(self) -> None:
        """
        GIVEN:
            - Existing config with llm_api_key specified
        WHEN:
            - API to update llm_api_key is called with all *s
            - API to update llm_api_key is called with empty string
        THEN:
            - llm_api_key is unchanged
            - llm_api_key is set to None
        """
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.llm_api_key = "1234567890"
        config.save()

        # Test with all *
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_api_key": "*" * 32,
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.llm_api_key, "1234567890")
        # Test with empty string
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_api_key": "",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.llm_api_key, None)

    def test_update_remote_ocr_api_key(self) -> None:
        """
        GIVEN:
            - Existing config with remote_ocr_api_key specified
        WHEN:
            - API to update remote_ocr_api_key is called with all *s
            - API to update remote_ocr_api_key is called with empty string
        THEN:
            - remote_ocr_api_key is unchanged
            - remote_ocr_api_key is set to None
        """
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.remote_ocr_api_key = "1234567890"
        config.save()

        # Test with all *
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "remote_ocr_api_key": "*" * 32,
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.remote_ocr_api_key, "1234567890")
        # Test with empty string
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "remote_ocr_api_key": "",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.remote_ocr_api_key, None)

    def test_enable_ai_index_triggers_update(self) -> None:
        """
        GIVEN:
            - Existing config with AI disabled
        WHEN:
            - Config is updated to enable AI with llm_embedding_backend
        THEN:
            - LLM index is triggered to update
        """
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = False
        config.llm_embedding_backend = None
        config.save()

        with (
            patch("documents.tasks.llmindex_index.apply_async") as mock_update,
            patch("paperless_ai.indexing.llm_index_exists") as mock_exists,
        ):
            mock_exists.return_value = False
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps(
                    {
                        "ai_enabled": True,
                        "llm_embedding_backend": "openai-like",
                    },
                ),
                content_type="application/json",
            )
            mock_update.assert_called_once()

    @override_settings(AI_ENABLED=True, LLM_EMBEDDING_BACKEND=None)
    def test_external_ai_setting_triggers_index_update(self) -> None:
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = None
        config.llm_embedding_backend = None
        config.save()

        with (
            patch("documents.tasks.llmindex_index.apply_async") as mock_update,
            patch("paperless_ai.indexing.llm_index_exists", return_value=False),
        ):
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps({"llm_embedding_backend": "openai-like"}),
                content_type="application/json",
            )

        mock_update.assert_called_once()

    def test_update_llm_embedding_chunk_size_triggers_rebuild(self) -> None:
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = True
        config.llm_embedding_backend = "openai-like"
        config.llm_embedding_chunk_size = 1024
        config.save()

        with (
            patch("documents.tasks.llmindex_index.apply_async") as mock_update,
            patch("paperless_ai.indexing.llm_index_exists") as mock_exists,
        ):
            mock_exists.return_value = True
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps({"llm_embedding_chunk_size": 512}),
                content_type="application/json",
            )
            mock_update.assert_called_once()
            self.assertEqual(mock_update.call_args.kwargs["kwargs"], {"rebuild": True})

    def test_update_llm_context_size_triggers_rebuild(self) -> None:
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = True
        config.llm_embedding_backend = "openai-like"
        config.llm_context_size = 8192
        config.save()

        with (
            patch("documents.tasks.llmindex_index.apply_async") as mock_update,
            patch("paperless_ai.indexing.llm_index_exists") as mock_exists,
        ):
            mock_exists.return_value = True
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps({"llm_context_size": 4096}),
                content_type="application/json",
            )
            mock_update.assert_called_once()
            self.assertEqual(mock_update.call_args.kwargs["kwargs"], {"rebuild": True})

    def test_update_llm_embedding_model_triggers_rebuild(self) -> None:
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = True
        config.llm_embedding_backend = "openai-like"
        config.llm_embedding_model = "text-embedding-3-small"
        config.save()

        with patch("documents.tasks.llmindex_index.apply_async") as mock_update:
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps({"llm_embedding_model": "text-embedding-3-large"}),
                content_type="application/json",
            )
            mock_update.assert_called_once()
            self.assertEqual(mock_update.call_args.kwargs["kwargs"], {"rebuild": True})

    def test_enable_ai_index_with_config_change_triggers_rebuild(self) -> None:
        config = ApplicationConfiguration.objects.first()
        assert config is not None
        config.ai_enabled = False
        config.llm_embedding_backend = "openai-like"
        config.llm_embedding_model = "text-embedding-3-small"
        config.save()

        with (
            patch("documents.tasks.llmindex_index.apply_async") as mock_update,
            patch("paperless_ai.indexing.llm_index_exists") as mock_exists,
        ):
            mock_exists.return_value = True
            self.client.patch(
                f"{self.ENDPOINT}1/",
                json.dumps(
                    {
                        "ai_enabled": True,
                        "llm_embedding_model": "text-embedding-3-large",
                    },
                ),
                content_type="application/json",
            )
            mock_update.assert_called_once()
            self.assertEqual(mock_update.call_args.kwargs["kwargs"], {"rebuild": True})

    @override_settings(LLM_ALLOW_INTERNAL_ENDPOINTS=False)
    def test_update_llm_endpoint_blocks_internal_endpoint_when_disallowed(self) -> None:
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_endpoint": "http://127.0.0.1:11434",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("non-public address", str(response.data).lower())

    @override_settings(LLM_ALLOW_INTERNAL_ENDPOINTS=False)
    def test_update_llm_embedding_endpoint_blocks_internal_endpoint_when_disallowed(
        self,
    ) -> None:
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "llm_embedding_endpoint": "http://127.0.0.1:11434",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("non-public address", str(response.data).lower())

    @override_settings(REMOTE_OCR_ALLOW_INTERNAL_ENDPOINTS=False)
    def test_update_remote_ocr_endpoint_blocks_internal_endpoint_when_disallowed(
        self,
    ) -> None:
        """
        GIVEN:
            - Internal remote OCR endpoints are disallowed
        WHEN:
            - The config is updated with a remote OCR endpoint resolving internally
        THEN:
            - The request is rejected
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "remote_ocr_endpoint": "http://127.0.0.1:5000",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("non-public address", str(response.data).lower())

    @override_settings(REMOTE_OCR_ALLOW_INTERNAL_ENDPOINTS=True)
    def test_update_remote_ocr_endpoint_allows_internal_endpoint_by_default(
        self,
    ) -> None:
        """
        GIVEN:
            - Internal remote OCR endpoints are allowed (the default)
        WHEN:
            - The config is updated with a remote OCR endpoint resolving internally
        THEN:
            - The request is accepted, preserving existing self-hosted deployments
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "remote_ocr_endpoint": "http://127.0.0.1:5000",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["remote_ocr_endpoint"],
            "http://127.0.0.1:5000",
        )

    @override_settings(REMOTE_OCR_ALLOW_INTERNAL_ENDPOINTS=False)
    def test_update_remote_ocr_endpoint_empty_value_skips_validation(
        self,
    ) -> None:
        """
        GIVEN:
            - Internal remote OCR endpoints are disallowed
        WHEN:
            - The config is updated with an empty remote OCR endpoint
        THEN:
            - The request is accepted; clearing the field never needs
              outbound URL validation
        """
        response = self.client.patch(
            f"{self.ENDPOINT}1/",
            json.dumps(
                {
                    "remote_ocr_endpoint": "",
                },
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["remote_ocr_endpoint"], "")
