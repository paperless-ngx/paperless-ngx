from pathlib import Path

from imagehash import average_hash
from PIL import Image
from pytest_mock import MockerFixture

from paperless.parsers.mail import MailDocumentParser


class TestMailThumbnail:
    # Rasterizer versions shift a few pixels, so compare perceptual hashes by
    # Hamming distance (out of 18 * 18 = 324 bits) rather than for equality
    MAX_HASH_DISTANCE = 8

    @classmethod
    def assert_thumbnails_similar(cls, generated: Path, expected: Path) -> None:
        with (
            Image.open(generated) as generated_image,
            Image.open(expected) as expected_image,
        ):
            distance = average_hash(generated_image, 18) - average_hash(
                expected_image,
                18,
            )
        assert distance <= cls.MAX_HASH_DISTANCE, (
            f"Thumbnail {generated} differs from {expected} by {distance} bits "
            f"(max {cls.MAX_HASH_DISTANCE})"
        )

    def test_get_thumbnail(
        self,
        mocker: MockerFixture,
        mail_parser: MailDocumentParser,
        simple_txt_email_file: Path,
        simple_txt_email_pdf_file: Path,
        simple_txt_email_thumbnail_file: Path,
    ) -> None:
        """
        GIVEN:
            - A simple text email file
            - Mocked PDF generation returning a known PDF
        WHEN:
            - The thumbnail is requested
        THEN:
            - The returned thumbnail image file shall match the expected hash
        """
        mock_generate_pdf = mocker.patch(
            "paperless.parsers.mail.MailDocumentParser.generate_pdf",
        )
        mock_generate_pdf.return_value = simple_txt_email_pdf_file

        thumb = mail_parser.get_thumbnail(simple_txt_email_file, "message/rfc822")

        assert thumb.exists()
        assert thumb.is_file()

        self.assert_thumbnails_similar(thumb, simple_txt_email_thumbnail_file)
