from pathlib import Path

import pikepdf
import pytest
from pytest_django.fixtures import Settings

from paperless.parsers.mail import MailDocumentParser
from paperless.parsers.mail import html_text
from paperless.parsers.office import OfficeDocumentParser
from paperless.parsers.utils import extract_pdf_text
from paperless_mail.models import MailRule

SAMPLES = Path(__file__).parents[1] / "samples"
LAYOUT = MailRule.PdfLayout


def test_html_text() -> None:
    assert html_text(
        "<style>omit</style><p>One<br>two<script>omit</script> &amp; three</p>",
    ).split() == ["One", "two", "&", "three"]


def test_html_text_does_not_expand_external_entity(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("LOCAL_SECRET")
    source = (
        '<!DOCTYPE html [<!ENTITY secret SYSTEM "'
        + secret.as_uri()
        + '">]><html><body>&secret;</body></html>'
    )
    assert "LOCAL_SECRET" not in html_text(source)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("sample.doc", "This is a test document, saved in the older .doc format"),
        ("sample.docx", "This is an DOCX test document, also made September 14, 2022"),
        ("sample.odt", "This is an ODT test document, created September 14, 2022"),
        ("multi-part-broken.odt", None),
    ],
)
def test_office(filename: str, expected: str | None, settings: Settings) -> None:
    settings.OCR_OUTPUT_TYPE = "pdfa"
    path = SAMPLES / "office" / filename
    mime = next(
        m
        for m, e in OfficeDocumentParser.supported_mime_types().items()
        if e == path.suffix
    )
    with OfficeDocumentParser() as parser:
        parser.parse(path, mime, produce_archive=False)
        if expected:
            assert expected in " ".join(parser.get_text().split())
        assert parser.get_page_count(path, mime)
        assert parser.get_thumbnail(path, mime).is_file()
        if filename == "sample.odt":
            assert parser.extract_metadata(path, mime)
        elif filename == "sample.docx":
            assert parser.extract_metadata(path, mime) == []
        archive = parser.get_archive_path()
        assert archive is not None
        with pikepdf.open(archive) as pdf:
            assert pdf.open_metadata().pdfa_status == "2B"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("sample", "layout", "pages"),
    [
        ("simple_text", LAYOUT.HTML_ONLY, 1),
        ("html", LAYOUT.TEXT_HTML, 2),
        ("html", LAYOUT.HTML_TEXT, 2),
        ("html", LAYOUT.TEXT_ONLY, 1),
        ("html", LAYOUT.HTML_ONLY, 1),
    ],
)
def test_email(
    settings: Settings,
    sample: str,
    layout: MailRule.PdfLayout,
    pages: int,
) -> None:
    settings.OCR_OUTPUT_TYPE = "pdfa"
    settings.EMAIL_PARSE_DEFAULT_LAYOUT = layout
    path = SAMPLES / "mail" / f"{sample}.eml"
    with MailDocumentParser() as parser:
        parser.parse(path, "message/rfc822", produce_archive=False)
        assert parser.get_date()
        assert parser.get_thumbnail(path, "message/rfc822").is_file()
        archive = parser.get_archive_path()
        assert archive is not None
        text = extract_pdf_text(archive)
        assert text
        with pikepdf.open(archive) as pdf:
            assert len(pdf.pages) == pages
            assert pdf.open_metadata().pdfa_status == "2B"
            if sample == "html":
                assert "HTML content: Some Text" in parser.get_text()
                assert "600+kbfile.txt" in parser.get_text()
                assert ("Subject" in text.split("\f")[0]) == (
                    layout in (LAYOUT.TEXT_HTML, LAYOUT.TEXT_ONLY)
                )
                # Both pages may reference the same image resource.
                images = {
                    image.objgen
                    for page in pdf.pages
                    for image in page.get_images().values()
                }
                assert len(images) == int(layout != LAYOUT.TEXT_ONLY)
                if layout != LAYOUT.TEXT_ONLY:
                    assert "Paragraph unchanged." in text
            else:
                assert "simple Text Mail" in text


def test_ooxml_metadata(tmp_path: Path) -> None:
    from zipfile import ZipFile

    path = tmp_path / "test.docx"
    with ZipFile(path, "w") as source:
        source.writestr(
            "docProps/core.xml",
            '<root xmlns:d="urn:test"><d:created>2020-01-01T12:00:00Z</d:created></root>',
        )
    with OfficeDocumentParser() as parser:
        assert parser.extract_metadata(
            path,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ) == [
            {
                "namespace": "urn:test",
                "prefix": "d",
                "key": "created",
                "value": "2020-01-01T12:00:00Z",
            },
        ]


def test_ooxml_metadata_does_not_expand_external_entity(tmp_path: Path) -> None:
    from zipfile import ZipFile

    secret = tmp_path / "secret.txt"
    secret.write_text("LOCAL_SECRET")
    document = tmp_path / "test.docx"
    with ZipFile(document, "w") as source:
        source.writestr(
            "docProps/core.xml",
            '<!DOCTYPE root [<!ENTITY secret SYSTEM "'
            + secret.as_uri()
            + '">]><root><created>&secret;</created></root>',
        )
    with OfficeDocumentParser() as parser:
        assert (
            parser.extract_metadata(
                document,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            == []
        )


@pytest.mark.django_db
@pytest.mark.parametrize("external", [True, False])
def test_office_image_links(tmp_path: Path, *, external: bool) -> None:
    from zipfile import ZipFile

    source = SAMPLES / "office" / "sample.odt"
    image = SAMPLES / "tesseract" / "simple.png"
    document = tmp_path / "linked.odt"
    image_url = image.as_uri() if external else "Pictures/test.png"
    linked_image = (
        '<text:p><draw:frame svg:width="4cm" svg:height="4cm">'
        f'<draw:image xlink:href="{image_url}" '
        'xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/>'
        "</draw:frame></text:p>"
    )
    with ZipFile(source) as original, ZipFile(document, "w") as modified:
        for member in original.infolist():
            data = original.read(member.filename)
            if member.filename == "content.xml":
                data = data.replace(
                    b"</office:text>",
                    linked_image.encode() + b"</office:text>",
                )
            elif member.filename == "META-INF/manifest.xml" and not external:
                data = data.replace(
                    b"</manifest:manifest>",
                    b'<manifest:file-entry manifest:full-path="Pictures/test.png" '
                    b'manifest:media-type="image/png"/></manifest:manifest>',
                )
            modified.writestr(member, data)
        if not external:
            modified.writestr("Pictures/test.png", image.read_bytes())

    with OfficeDocumentParser() as parser:
        parser.parse(document, "application/vnd.oasis.opendocument.text")
        archive = parser.get_archive_path()
        assert archive is not None
        with pikepdf.open(archive) as pdf:
            assert sum(len(page.get_images()) for page in pdf.pages) == int(
                not external,
            )


@pytest.mark.django_db
def test_docx_blocks_linked_local_image(tmp_path: Path) -> None:
    from zipfile import ZipFile

    source = SAMPLES / "office" / "sample.docx"
    image = SAMPLES / "tesseract" / "simple.png"
    document = tmp_path / "linked.docx"
    relationship = (
        '<Relationship Id="rId6" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
        f'Target="{image.as_uri()}" TargetMode="External"/>'
    )
    drawing = (
        '<w:p><w:r><w:drawing><wp:inline><wp:extent cx="1524000" cy="1524000"/>'
        '<wp:docPr id="1" name="Picture 1"/><a:graphic><a:graphicData '
        'uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="Picture 1"/>'
        '<pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:link="rId6"/>'
        "<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>"
        '<a:xfrm><a:off x="0" y="0"/><a:ext cx="1524000" cy="1524000"/>'
        "</a:xfrm>"
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    with ZipFile(source) as original, ZipFile(document, "w") as modified:
        for member in original.infolist():
            data = original.read(member.filename)
            if member.filename == "word/document.xml":
                data = data.replace(b"</w:body>", drawing.encode() + b"</w:body>")
            elif member.filename == "word/_rels/document.xml.rels":
                data = data.replace(
                    b"</Relationships>",
                    relationship.encode() + b"</Relationships>",
                )
            modified.writestr(member, data)

    with OfficeDocumentParser() as parser:
        parser.parse(
            document,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        archive = parser.get_archive_path()
        assert archive is not None
        with pikepdf.open(archive) as pdf:
            assert all(not page.get_images() for page in pdf.pages)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/hosts",
        "https://example.org/image",
        "cid:missing",
        "data:text/plain,test",
    ],
)
def test_email_blocks_unknown_resources(url: str) -> None:
    from paperless.parsers.render_mail import EmbeddedImages

    with pytest.raises(ValueError, match="disabled"):
        EmbeddedImages({}).fetch(url)


def test_invalid_conversion(tmp_path: Path) -> None:
    import sys

    from documents.parsers import ParseError
    from paperless.parsers.utils import run_pdf_converter

    with pytest.raises(ParseError, match="failed to produce"):
        run_pdf_converter([sys.executable, "-c", "pass"], tmp_path / "missing.pdf")


@pytest.mark.parametrize(
    "body",
    [
        '<img src="{url}">',
        '<style>body {{ background-image: url("{url}") }}</style>',
    ],
)
def test_email_render_does_not_read_local_image(tmp_path: Path, body: str) -> None:
    import json
    import subprocess
    import sys

    from paperless.parsers import render_mail

    image = SAMPLES / "tesseract" / "simple.png"
    (tmp_path / "body.html").write_text(
        f"<html><body>{body.format(url=image.as_uri())}Safe text</body></html>",
    )
    (tmp_path / "mail.json").write_text(json.dumps([["body.html"], {}, 0]))
    subprocess.run(
        [sys.executable, str(Path(render_mail.__file__))],
        cwd=tmp_path,
        check=True,
        timeout=30,
    )
    with pikepdf.open(tmp_path / "mail.pdf") as pdf:
        assert all(not page.get_images() for page in pdf.pages)


def test_conversion_timeout(tmp_path: Path, settings: Settings) -> None:
    import sys

    from documents.parsers import ParseError
    from paperless.parsers.utils import run_pdf_converter

    settings.CELERY_TASK_TIME_LIMIT = 1
    with pytest.raises(ParseError, match="timed out"):
        run_pdf_converter(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            tmp_path / "mail.pdf",
        )


@pytest.mark.django_db
def test_rule_overrides_default(
    settings: Settings,
    mail_parser: MailDocumentParser,
) -> None:
    from unittest.mock import patch

    from paperless.parsers import ParserContext

    settings.EMAIL_PARSE_DEFAULT_LAYOUT = LAYOUT.TEXT_HTML
    settings.OCR_OUTPUT_TYPE = "pdf"
    mail_parser.configure(ParserContext(mailrule_id=1))
    with patch.object(
        MailRule.objects,
        "get",
        return_value=MailRule(pdf_layout=LAYOUT.HTML_ONLY),
    ):
        mail_parser.parse(SAMPLES / "mail/html.eml", "message/rfc822")
    archive = mail_parser.get_archive_path()
    assert archive is not None
    text = extract_pdf_text(archive)
    assert text and "Paragraph unchanged." in text and "Subject" not in text
    with pikepdf.open(archive) as pdf:
        assert not pdf.open_metadata().pdfa_status
