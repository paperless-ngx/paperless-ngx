from __future__ import annotations

from whoosh_compat import FieldKind
from whoosh_compat import FieldSpec
from whoosh_compat import Multitoken
from whoosh_compat import SubpathSpec

# Internal-only schema fields with no query-syntax meaning of their own
# (sort shadow fields, bigram CJK fields, simple_title/simple_content,
# autocomplete_word, notes_text) are NOT represented here, they are
# declared in _schema.py's field_descriptors().
#
# analyzer/pattern_normalizer are deliberately left at FieldSpec's default
# (None): they're language-specific and only meaningful to whoosh-compat's
# parser, so _registry.py attaches them per-language via dataclasses.replace()
# rather than PUBLIC_FIELDS declaring them itself. _schema.py only reads
# name/kind/fast and never sees the analyzer at all.
#
# TEXT and JSON fields set multitoken=AND, so a term the analyzer splits
# (ORD-2003, 123.50, 2026-03-15) requires every part. Left at DEFAULT, the
# parts take the combinator of the nearest group, and a bare term sits in
# the Or that fans it out across the default fields, so ORD-2003 would match
# any document containing just "ord".
PUBLIC_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("title", FieldKind.TEXT, multitoken=Multitoken.AND),
    FieldSpec("content", FieldKind.TEXT, multitoken=Multitoken.AND),
    FieldSpec("correspondent", FieldKind.TEXT, multitoken=Multitoken.AND),
    FieldSpec(
        "document_type",
        FieldKind.TEXT,
        multitoken=Multitoken.AND,
        aliases=("type",),
    ),
    FieldSpec(
        "storage_path",
        FieldKind.TEXT,
        multitoken=Multitoken.AND,
        aliases=("path",),
    ),
    FieldSpec("original_filename", FieldKind.TEXT, multitoken=Multitoken.AND),
    FieldSpec("tag", FieldKind.TEXT, multitoken=Multitoken.AND, comma_values=True),
    FieldSpec("checksum", FieldKind.KEYWORD),
    FieldSpec("asn", FieldKind.U64, fast=True),
    FieldSpec("page_count", FieldKind.U64, fast=True),
    FieldSpec("num_notes", FieldKind.U64, fast=True),
    FieldSpec("created", FieldKind.DATE, date_only=True, fast=True),
    FieldSpec("modified", FieldKind.DATETIME, fast=True),
    FieldSpec("added", FieldKind.DATETIME, fast=True),
    FieldSpec(
        "notes",
        FieldKind.JSON,
        multitoken=Multitoken.AND,
        subpaths={"user": SubpathSpec(), "note": SubpathSpec(default=True)},
    ),
    FieldSpec(
        "custom_fields",
        FieldKind.JSON,
        multitoken=Multitoken.AND,
        subpaths={"name": SubpathSpec(), "value": SubpathSpec(default=True)},
    ),
    FieldSpec(
        "barcodes",
        FieldKind.JSON,
        multitoken=Multitoken.AND,
        subpaths={"value": SubpathSpec(default=True), "format": SubpathSpec()},
    ),
)
