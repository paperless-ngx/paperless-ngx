"""Office file previews and searchable text via headless LibreOffice."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Self
from zipfile import BadZipFile
from zipfile import ZipFile

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from lxml import etree

from documents.parsers import make_thumbnail_from_pdf
from paperless.parsers.utils import extract_pdf_text
from paperless.parsers.utils import get_page_count_for_pdf
from paperless.parsers.utils import pdfa_level
from paperless.parsers.utils import post_process_text
from paperless.parsers.utils import run_pdf_converter
from paperless.version import __full_version_str__

if TYPE_CHECKING:
    import datetime
    from types import TracebackType

    from paperless.parsers import MetadataEntry
    from paperless.parsers import ParserContext

_SUPPORTED_MIME_TYPES: dict[str, str] = {
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow": ".ppsx",
    "application/vnd.oasis.opendocument.presentation": ".odp",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.graphics": ".odg",
    "text/rtf": ".rtf",
}


class OfficeDocumentParser:
    name = "Paperless-ngx Office Parser"
    version = __full_version_str__
    author = "Paperless-ngx Contributors"
    url = "https://github.com/paperless-ngx/paperless-ngx"

    @classmethod
    def supported_mime_types(cls) -> dict[str, str]:
        return _SUPPORTED_MIME_TYPES

    @classmethod
    def score(
        cls,
        mime_type: str,
        filename: str,
        path: Path | None = None,
    ) -> int | None:
        return 10 if mime_type in _SUPPORTED_MIME_TYPES else None

    @property
    def can_produce_archive(self) -> bool:
        return False

    @property
    def requires_pdf_rendition(self) -> bool:
        return True

    def __init__(self, logging_group: object = None) -> None:
        settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        self._tempdir = Path(
            tempfile.mkdtemp(prefix="paperless-", dir=settings.SCRATCH_DIR),
        )
        self._text: str | None = None
        self._date: datetime.datetime | None = None
        self._archive_path: Path | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        shutil.rmtree(self._tempdir, ignore_errors=True)

    def configure(self, context: ParserContext) -> None:
        pass

    def get_text(self) -> str:
        return self._text or ""

    def get_date(self) -> datetime.datetime | None:
        return self._date

    def get_archive_path(self) -> Path | None:
        return self._archive_path

    def get_page_count(self, document_path: Path, mime_type: str) -> int | None:
        return (
            get_page_count_for_pdf(self._archive_path) if self._archive_path else None
        )

    def parse(
        self,
        document_path: Path,
        mime_type: str,
        *,
        produce_archive: bool = True,
    ) -> None:
        self._archive_path = self._convert_to_pdf(document_path, mime_type)
        self._text = post_process_text(extract_pdf_text(self._archive_path))
        for entry in self.extract_metadata(document_path, mime_type):
            if entry["key"] in {"created", "creation-date"}:
                try:
                    date = parse_datetime(entry["value"])
                except ValueError:
                    continue
                if date:
                    self._date = (
                        timezone.make_aware(date) if timezone.is_naive(date) else date
                    )
                    break

    def extract_metadata(
        self,
        document_path: Path,
        mime_type: str,
    ) -> list[MetadataEntry]:
        if "openxmlformats" in mime_type:
            member = "docProps/core.xml"
        elif "opendocument" in mime_type:
            member = "meta.xml"
        else:
            return []
        try:
            with ZipFile(document_path) as source, source.open(member) as stream:
                data = stream.read(1_048_577)
            if len(data) > 1_048_576:
                return []
            root = etree.fromstring(
                data,
                parser=etree.XMLParser(resolve_entities=False, no_network=True),
            )
            return [
                {
                    "namespace": etree.QName(el).namespace or "",
                    "prefix": el.prefix or "",
                    "key": etree.QName(el).localname,
                    "value": el.text.strip(),
                }
                for el in root.iterdescendants()
                if isinstance(el.tag, str) and el.text and el.text.strip()
            ]
        except (BadZipFile, KeyError, OSError, RuntimeError, etree.XMLSyntaxError):
            return []

    def get_thumbnail(self, document_path: Path, mime_type: str) -> Path:
        if self._archive_path is None:
            self._archive_path = self._convert_to_pdf(document_path, mime_type)
        return make_thumbnail_from_pdf(self._archive_path, self._tempdir)

    def _convert_to_pdf(
        self,
        document_path: Path,
        mime_type: str,
    ) -> Path:
        suffix = _SUPPORTED_MIME_TYPES[mime_type]
        if suffix in {".xls", ".xlsx", ".ods"}:
            module = "calc"
        elif suffix in {".ppt", ".pptx", ".ppsx", ".odp"}:
            module = "impress"
        elif suffix == ".odg":
            module = "draw"
        else:
            module = "writer"
        work = self._tempdir.resolve()
        source = work / f"input{suffix}"
        shutil.copyfile(document_path, source)
        profile = work / "profile"
        profile.mkdir(exist_ok=True)
        user = profile / "user"
        user.mkdir(exist_ok=True)
        (user / "registrymodifications.xcu").write_text(
            '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
            '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
            '<prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse">'
            "<value>true</value></prop>"
            "</item></oor:items>",
        )
        options = json.dumps(
            {"SelectPdfVersion": {"type": "long", "value": str(pdfa_level())}},
        )
        return run_pdf_converter(
            [
                "soffice",
                f"-env:UserInstallation={profile.as_uri()}",
                "--headless",
                "--norestore",
                "--convert-to",
                f"pdf:{module}_pdf_Export:{options}",
                "--outdir",
                str(work),
                str(source),
            ],
            work / "input.pdf",
        )
