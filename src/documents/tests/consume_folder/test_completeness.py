from __future__ import annotations

from pathlib import Path

import pytest

from documents.consume_folder.completeness import Completeness
from documents.consume_folder.completeness import check_completeness

PDF = "application/pdf"
PNG = "image/png"

COMPLETE = Completeness.COMPLETE
INCOMPLETE = Completeness.INCOMPLETE


def check(tmp_path: Path, content: bytes, mime: str) -> Completeness:
    path = tmp_path / "file"
    path.write_bytes(content)
    return check_completeness(path, mime)


class TestPdf:
    def test_real_file(self, simple_digital_pdf_file: Path) -> None:
        assert check_completeness(simple_digital_pdf_file, PDF) is COMPLETE

    @pytest.mark.parametrize(
        ("tail", "expected"),
        [
            pytest.param(
                b"startxref\n9\n%%EOF\r\n\x00\x00",
                COMPLETE,
                id="trailing-padding",
            ),
            pytest.param(b"%%EOF", COMPLETE, id="no-startxref"),
            pytest.param(b"startxref\n0\n%%EOF", INCOMPLETE, id="zero-offset"),
            pytest.param(
                b"startxref\n9\n%%EOF startxref\n999999\n%%EOF",
                INCOMPLETE,
                id="last-startxref-counts",
            ),
        ],
    )
    def test_tail(self, tmp_path: Path, tail: bytes, expected: Completeness) -> None:
        assert check(tmp_path, b"%PDF-1.7\n1 0 obj\n" + tail, PDF) is expected

    def test_cut_just_after_earlier_revision(self, tmp_path: Path) -> None:
        first = b"%PDF-1.7\n1 0 obj\nstartxref\n9\n%%EOF\n"
        content = first + b"2 0 obj\n<< /Type /Page /Parent 1 0 R >>\nendobj\n"

        for extra in range(1, 21):
            assert check(tmp_path, content[: len(first) + extra], PDF) is INCOMPLETE

    @pytest.mark.parametrize(
        ("missing", "expected"),
        [(0, COMPLETE), (1, INCOMPLETE)],
    )
    def test_linearized_length(
        self,
        tmp_path: Path,
        missing: int,
        expected: Completeness,
    ) -> None:
        template = b"%%PDF-1.7\n1 0 obj\n<< /Linearized 1 /L %04d >>\nendobj\n%%%%EOF"
        size = len(template % 0)

        assert check(tmp_path, template % (size + missing), PDF) is expected

    def test_length_of_another_object_is_not_the_linearized_length(
        self,
        tmp_path: Path,
    ) -> None:
        content = b"%PDF-1.7\n<< /Linearized 1 >>\n<< /L 999999 >>\n%%EOF"

        assert check(tmp_path, content, PDF) is COMPLETE


class TestPng:
    @pytest.mark.parametrize(
        ("missing", "expected"),
        [(0, COMPLETE), (4, INCOMPLETE)],
    )
    def test_final_checksum(
        self,
        tmp_path: Path,
        missing: int,
        expected: Completeness,
    ) -> None:
        content = (Path(__file__).parents[1] / "samples" / "simple.png").read_bytes()

        assert check(tmp_path, content[: len(content) - missing], PNG) is expected


class TestOtherTypes:
    def test_unchecked_type_is_unknown(self, tmp_path: Path) -> None:
        assert check(tmp_path, b"content", "image/jpeg") is Completeness.UNKNOWN
