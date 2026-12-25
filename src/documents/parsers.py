from __future__ import annotations

import logging
import mimetypes
import shutil
import subprocess
from enum import Enum
from pathlib import Path
from typing import Final

from django.conf import settings

from documents.utils import copy_file_with_basic_stats
from documents.utils import run_subprocess
from paperless.parsers.registry import get_parser_registry

logger = logging.getLogger("paperless.parsing")


def is_mime_type_supported(mime_type: str) -> bool:
    """
    Returns True if the mime type is supported, False otherwise
    """
    return get_parser_registry().get_parser_for_file(mime_type, "") is not None


def get_default_file_extension(mime_type: str) -> str:
    """
    Returns the default file extension for a mimetype, or
    an empty string if it could not be determined
    """
    parser_class = get_parser_registry().get_parser_for_file(mime_type, "")
    if parser_class is not None:
        supported = parser_class.supported_mime_types()
        if mime_type in supported:
            return supported[mime_type]

    ext = mimetypes.guess_extension(mime_type)
    return ext if ext else ""


def is_recoverable_pdf(mime_type: str, path: Path) -> bool:
    """
    Returns True if the file is likely a PDF which only has the wrong mime type
    and so is worth repairing with qpdf during consumption
    """
    return (
        path.suffix.lower() == ".pdf"
        and mime_type in settings.CONSUMER_PDF_RECOVERABLE_MIME_TYPES
    )


def is_consumable(mime_type: str, path: Path) -> bool:
    """
    Returns True if consuming the file could succeed, False if no parser
    would ever accept it
    """
    registry = get_parser_registry()
    # Local parsers are asked first, the built-in remote parser reads its
    # configuration from the database and adds no types of its own
    return any(
        registry.get_parser_for_file(
            mime_type,
            path.name,
            path=path,
            allow_remote=allow_remote,
        )
        is not None
        for allow_remote in (False, True)
    ) or is_recoverable_pdf(mime_type, path)


def get_default_thumbnail() -> Path:
    """
    Returns the path to a generic thumbnail
    """
    return (Path(__file__).parent / "resources" / "document.webp").resolve()


_THUMBNAIL_MAX_WIDTH: Final[int] = 500
_THUMBNAIL_MAX_HEIGHT: Final[int] = 5000
# Used only when the page geometry cannot be read
_THUMBNAIL_FALLBACK_DPI: Final[int] = 150
# Applied before supersampling, so tiny pages are not enlarged
_THUMBNAIL_MAX_DPI: Final[int] = 300
# Rendering at a multiple and downsampling keeps text crisper
_THUMBNAIL_SUPERSAMPLE: Final[int] = 2


class PageImageFormat(Enum):
    """
    Image formats a PDF page can be rasterized to, each with the suffix
    pdftoppm gives the file and the arguments which select it.
    """

    PNG = (".png", ("-png",))
    JPEG = (".jpg", ("-jpeg", "-jpegopt", "quality=90"))
    # Uncompressed grayscale
    PGM = (".pgm", ("-gray",))

    def __init__(self, suffix: str, pdftoppm_args: tuple[str, ...]) -> None:
        self.suffix = suffix
        self.pdftoppm_args = pdftoppm_args


def rasterize_pdf_page(
    in_path: Path,
    out_stem: Path,
    *,
    dpi: float,
    image_format: PageImageFormat = PageImageFormat.PNG,
    page: int = 1,
    timeout: float | None = None,
    logging_group=None,
) -> Path:
    """
    Rasterizes one page of a PDF to an image with pdftoppm.

    Args:
        in_path: The PDF to render.
        out_stem: Where to write the image, without a suffix.
        dpi: Resolution, which may be fractional.
        image_format: The image format to write, PNG by default.
        page: The 1-based page number to render, the first page by default.
        timeout: Seconds to allow pdftoppm to run, no limit by default.
        logging_group: Group attached to the debug log record.

    Returns:
        The one file written, out_stem plus the format's suffix.

    Raises:
        ParseError: pdftoppm failed, timed out or could not render the page.
    """
    args = [
        "pdftoppm",
        # Only the requested page is needed, first and last page are the same
        "-f",
        str(page),
        "-l",
        str(page),
        # Resolution in DPI, which may be fractional
        "-r",
        str(dpi),
        *image_format.pdftoppm_args,
        # Write exactly one file with no page number in its name, pdftoppm
        # appends the suffix itself
        "-singlefile",
        # Render the CropBox instead of the MediaBox, as a viewer would. This
        # must be the same box get_pdf_first_page_size_points measures, or the
        # DPI is computed for the wrong size
        "-cropbox",
        str(in_path),
        str(out_stem),
    ]

    logger.debug("Execute: " + " ".join(args), extra={"group": logging_group})

    try:
        run_subprocess(args, logger=logger, timeout=timeout)
    except subprocess.CalledProcessError as e:
        raise ParseError(f"pdftoppm failed at {args}") from e
    except subprocess.TimeoutExpired as e:
        raise ParseError(f"pdftoppm timed out after {timeout}s at {args}") from e
    except Exception as e:  # pragma: no cover
        raise ParseError("Unknown error running pdftoppm") from e

    # Not with_suffix, which would replace any dotted part of the name
    return out_stem.with_name(out_stem.name + image_format.suffix)


def encode_thumbnail_webp(
    png_path: Path,
    out_path: Path,
    *,
    supersample: int = 1,
) -> None:
    """
    Flattens alpha onto white, undoes supersampling, shrinks to fit and saves as WebP.
    """
    from PIL import Image

    try:
        with Image.open(png_path) as im:
            if im.mode in ("RGBA", "LA"):
                flattened = Image.new("RGB", im.size, (255, 255, 255))
                flattened.paste(im, mask=im.split()[-1])
            else:
                flattened = im.convert("RGB")

        # One resize avoids a second, softer pass: undo the supersample and
        # clamp to the bounds together, never enlarging
        scale = min(
            1 / supersample,
            _THUMBNAIL_MAX_WIDTH / flattened.width,
            _THUMBNAIL_MAX_HEIGHT / flattened.height,
        )
        if scale < 1:
            flattened = flattened.resize(
                (
                    max(1, round(flattened.width * scale)),
                    max(1, round(flattened.height * scale)),
                ),
                Image.Resampling.LANCZOS,
            )

        flattened.save(out_path, format="WEBP")
    except (OSError, Image.DecompressionBombError) as e:
        raise ParseError(f"Unable to encode thumbnail from {png_path}") from e


def _compute_thumbnail_dpi(in_path: Path, logging_group=None) -> tuple[float, int]:
    """
    Returns (dpi, supersample). Unknown geometry is not supersampled, since
    the render size cannot be bounded.

    The DPI is left fractional rather than floored at 1, so an oversized page
    still renders at about the thumbnail size instead of an unbounded raster.
    pdftoppm rounds pixel dimensions up, so the render is never short of the
    target; the shrink-only clamp in encode_thumbnail_webp trims any excess.
    """
    from paperless.parsers.utils import get_pdf_first_page_size_points

    size = get_pdf_first_page_size_points(in_path)
    if size is None:
        logger.debug(
            "Could not read PDF page size, using fallback DPI",
            extra={"group": logging_group},
        )
        return _THUMBNAIL_FALLBACK_DPI, 1

    width_pts, height_pts = size
    dpi_for_width = _THUMBNAIL_MAX_WIDTH * 72 / width_pts
    dpi_for_height = _THUMBNAIL_MAX_HEIGHT * 72 / height_pts
    return (
        min(_THUMBNAIL_MAX_DPI, dpi_for_width, dpi_for_height),
        _THUMBNAIL_SUPERSAMPLE,
    )


def _render_pdf_thumbnail(
    in_path: Path,
    png_stem: Path,
    out_path: Path,
    logging_group=None,
) -> None:
    dpi, supersample = _compute_thumbnail_dpi(in_path, logging_group=logging_group)
    png_path = rasterize_pdf_page(
        in_path,
        png_stem,
        dpi=dpi * supersample,
        logging_group=logging_group,
    )
    encode_thumbnail_webp(png_path, out_path, supersample=supersample)


def _repair_pdf_with_qpdf(in_path: Path, out_path: Path) -> None:
    # qpdf exits 3 after a repair; --warning-exit-0 keeps that from failing
    try:
        shutil.copy(in_path, out_path)
        run_subprocess(
            ["qpdf", "--warning-exit-0", "--replace-input", str(out_path)],
            logger=logger,
        )
    except (subprocess.CalledProcessError, OSError) as e:
        raise ParseError(f"qpdf repair failed for {in_path}") from e


def make_thumbnail_from_pdf_qpdf_fallback(
    in_path: Path,
    temp_dir: Path,
    logging_group=None,
) -> Path:
    png_stem = temp_dir / "page1_repaired"
    out_path = temp_dir / "convert_qpdf.webp"
    repaired_path = temp_dir / "repaired.pdf"

    logger.warning(
        "Thumbnail generation with pdftoppm failed, attempting qpdf repair and retry.",
        extra={"group": logging_group},
    )

    try:
        _repair_pdf_with_qpdf(in_path, repaired_path)
        _render_pdf_thumbnail(repaired_path, png_stem, out_path, logging_group)
        return out_path

    except ParseError as e:
        logger.error(f"Unable to make thumbnail after qpdf repair: {e}")
        # The caller might expect a generated thumbnail that can be moved,
        # so we need to copy it before it gets moved.
        # https://github.com/paperless-ngx/paperless-ngx/issues/3631
        default_thumbnail_path = temp_dir / "document.webp"
        copy_file_with_basic_stats(get_default_thumbnail(), default_thumbnail_path)
        return default_thumbnail_path


def make_thumbnail_from_pdf(in_path: Path, temp_dir: Path, logging_group=None) -> Path:
    """
    The thumbnail of a PDF is just a 500px wide image of the first page.
    """
    png_stem: Path = temp_dir / "page1"
    out_path: Path = temp_dir / "convert.webp"

    try:
        _render_pdf_thumbnail(in_path, png_stem, out_path, logging_group)
    except ParseError as e:
        logger.error(f"Unable to make thumbnail with pdftoppm: {e}")
        out_path = make_thumbnail_from_pdf_qpdf_fallback(
            in_path,
            temp_dir,
            logging_group,
        )

    return out_path


class ParseError(Exception):
    pass
