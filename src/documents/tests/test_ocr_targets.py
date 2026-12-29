from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from jinja2 import UndefinedError

from documents.models import CustomField
from documents.models import OcrTemplateTarget
from documents.models import OcrTemplateZone
from documents.templating.ocr_targets import EMPTY_ZONE
from documents.templating.ocr_targets import Money
from documents.templating.ocr_targets import TargetTemplateError
from documents.templating.ocr_targets import ZoneContextValue
from documents.templating.ocr_targets import combine_field_value
from documents.templating.ocr_targets import compile_target_template
from documents.zone_ocr import ZoneOcrReason
from documents.zone_ocr import ZoneReading
from documents.zone_ocr import evaluate_target
from documents.zone_ocr import type_zone_value
from paperless_testing.factories import CustomFieldFactory
from paperless_testing.factories import OcrTemplateTargetFactory
from paperless_testing.factories import OcrTemplateZoneFactory

ZONES = {
    "Date": date(2026, 4, 13),
    "Net": Decimal("12.50"),
    "Total": Money(Decimal("1234.50"), "EUR"),
    "Name": "KONTOÜBERSICHT",
    "Empty": EMPTY_ZONE,
}


class TestCombineFieldValue:
    """Tests for combining zone values into one field value."""

    @pytest.mark.parametrize(
        ("fmt", "zones", "expected"),
        [
            pytest.param(
                "",
                [("Same", "one"), ("Same", None), ("Same", "two")],
                "one two",
                id="default-format-preserves-zone-order-and-duplicate-names",
            ),
            pytest.param(
                "{ First } / {Second} / {Unknown}",
                [("First", "one"), ("Second", None)],
                "one",
                id="format-preserves-existing-missing-token-cleanup",
            ),
            pytest.param(
                "{Amount}",
                [("Amount", "-12.50")],
                "-12.50",
                id="negative-amount-sign-kept",
            ),
            pytest.param(
                "{Url}",
                [("Url", "http://x.com/a//b")],
                "http://x.com/a//b",
                id="url-double-slash-kept-verbatim",
            ),
            pytest.param(
                "{Value}",
                [("Value", "wait...")],
                "wait...",
                id="trailing-ellipsis-in-value-kept",
            ),
            pytest.param(
                "{A} / {B} / {C}",
                [("A", "a"), ("B", None), ("C", "c")],
                "a / c",
                id="middle-empty-token-drops-one-separator",
            ),
            pytest.param(
                "{A}{B}",
                [("A", "a"), ("B", None)],
                "a",
                id="trailing-empty-token-after-a-value-has-nothing-to-drop",
            ),
            pytest.param(
                "{A} / {B} / {C}",
                [("A", None), ("B", "b"), ("C", "c")],
                "b / c",
                id="leading-empty-token-drops-leading-separator",
            ),
            pytest.param(
                "{A} / {B} / {C}",
                [("A", "a"), ("B", "b"), ("C", None)],
                "a / b",
                id="trailing-empty-token-drops-trailing-separator",
            ),
            pytest.param(
                "Total: {A} / {B}",
                [("A", None), ("B", "b")],
                "Total: b",
                id="leading-literal-kept-before-empty-first-token",
            ),
            pytest.param(
                "- {A} {B}",
                [("A", None), ("B", "b")],
                "b",
                id="leading-separator-dropped-before-empty-first-token",
            ),
            pytest.param(
                "{Day}.{Month}.{Year}",
                [("Day", "12"), ("Month", "05"), ("Year", "2024")],
                "12.05.2024",
                id="all-tokens-present",
            ),
            pytest.param(
                "INV-{Number}",
                [("Number", "123")],
                "INV-123",
                id="literal-prefix-kept-with-value",
            ),
            pytest.param(
                "INV-{Number}",
                [("Number", None)],
                "",
                id="literal-prefix-dropped-when-every-token-empty",
            ),
            pytest.param(
                "{A} / {B}",
                [("A", None), ("B", "  ")],
                "",
                id="every-token-empty",
            ),
        ],
    )
    def test_combine_field_value(
        self,
        fmt: str,
        zones: list[tuple[str, str | None]],
        expected: str,
    ) -> None:
        """
        GIVEN:
            - A combine format and a list of (zone name, extracted value) pairs
        WHEN:
            - The zone values are combined into a single field value
        THEN:
            - The combined string matches the expected result
        """
        assert combine_field_value(fmt, zones) == expected


class TestTargetTemplate:
    """Tests for compiling and rendering OCR template target templates."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ('{{ zones["Date"] }}', "2026-04-13"),
            ('Statement {{ zones["Date"]|datetime("%Y-%m") }}', "Statement 2026-04"),
            ('{{ zones["Total"] }}', "EUR1234.50"),
            ('USD{{ zones["Total"].amount }}', "USD1234.50"),
            ('{{ zones["Net"] * 1.19 }}', "14.8750"),
            ('{{ 1.19 * zones["Net"] }}', "14.8750"),
            ('{{ zones["Name"]|capitalize }}', "Kontoübersicht"),
            ("Static title", "Static title"),
            ('{{ zones["Empty"]|capitalize }}', ""),
            ('{{ "Inv " ~ zones["Empty"] }}', "Inv "),
            ('{{ zones["Empty"]|default("X") }}', "X"),
            ('{% if zones["Empty"] %}Inv {{ zones["Empty"] }}{% endif %}', ""),
            ('{{ combine("{Name} - {Empty}", ["Name", "Empty"]) }}', "KONTOÜBERSICHT"),
            ('{{ combine("", ["Net", "Name"]) }}', "12.50 KONTOÜBERSICHT"),
            # A token outside the listed names is empty
            ('{{ combine("{Net} {Name}", ["Net"]) }}', "12.50"),
        ],
    )
    def test_renders(self, source: str, expected: str) -> None:
        """
        GIVEN:
            - A target template and typed zone values
        WHEN:
            - The template is compiled and rendered
        THEN:
            - The output matches the expected string
        """
        assert compile_target_template(source).render(ZONES) == expected

    @pytest.mark.parametrize(
        "source",
        [
            '{{ zones["Empty"]|datetime("%Y") }}',
            '{{ zones["Empty"].amount }}',
        ],
    )
    def test_empty_zone_raises_when_its_value_is_needed(self, source: str) -> None:
        """
        GIVEN:
            - A template that needs the value of an empty zone
        WHEN:
            - The template is rendered
        THEN:
            - An undefined error is raised
        """
        template = compile_target_template(source)

        with pytest.raises(UndefinedError):
            template.render(ZONES)

    @pytest.mark.parametrize(
        ("source", "references", "is_passthrough"),
        [
            ('{{ zones["B"] }}{{ zones["A"] }}{{ zones["B"] }}', ("B", "A"), False),
            ('{{ zones["A"] }}', ("A",), True),
            ('{{ zones["A"] }} ', ("A",), False),
            ('{{ zones["A"]|upper }}', ("A",), False),
            ('{{ combine("{A}", ["A", "B"]) }}', ("A", "B"), True),
            ("Static", (), False),
        ],
    )
    def test_references(
        self,
        source: str,
        references: tuple[str, ...],
        is_passthrough: bool,  # noqa: FBT001
    ) -> None:
        """
        GIVEN:
            - A target template
        WHEN:
            - The template is compiled
        THEN:
            - The referenced zone names and the passthrough flag are reported
        """
        template = compile_target_template(source)

        assert template.references == references
        assert template.is_passthrough is is_passthrough

    @pytest.mark.parametrize(
        "source",
        [
            '{{ zones["A" }}',
            '{{ zones["A"]|captialize }}',  # codespell:ignore
            "{{ zones.A }}",
            "{{ zones[name] }}",
            "{% for z in zones %}{% endfor %}",
            "{% set zones = 1 %}",
            "{% set zones.a = 1 %}",
            "{% break %}",
            "{% macro m(a, a) %}{% endmacro %}",
            pytest.param("{{ " + "(" * 5000 + "1" + ")" * 5000 + " }}", id="too-deep"),
            "{% macro combine(a, b) %}{% endmacro %}",
            "{% macro zones() %}{% endmacro %}",
            '{% include "other" %}',
            '{% import "other" as other %}',
            '{% if zones["A"] %}{{ zones["A"]|captialize }}{% endif %}',  # codespell:ignore
            '{% if zones["A"] is nosuchtest %}x{% endif %}',
            "{{ title }}",
            '{{ combine("{A}", names) }}',
            '{{ combine("{A}", ["A", 1]) }}',
            "{% set c = combine %}",
        ],
    )
    def test_rejected_at_compile(self, source: str) -> None:
        """
        GIVEN:
            - An invalid template, or one whose zone references cannot be known
        WHEN:
            - The template is compiled
        THEN:
            - A target template error is raised
        """
        with pytest.raises(TargetTemplateError):
            compile_target_template(source)

    @pytest.mark.parametrize(
        ("source", "message"),
        [
            pytest.param(
                '\n{{ zones["A" }}',
                "line 2: unexpected '}', expected ']'",
                id="template-line",
            ),
            pytest.param("{% break %}", "'break' outside loop", id="python-error"),
            pytest.param(
                "{{ " + "9" * 5000 + " }}",
                "Exceeds the limit (4300 digits)",
                id="integer-too-long",
            ),
        ],
    )
    def test_compile_error_message(self, source: str, message: str) -> None:
        """
        GIVEN:
            - A template which Jinja or Python cannot compile
        WHEN:
            - The template is compiled
        THEN:
            - The error gives the reason, and a line only if it is a line of
              the template
        """
        with pytest.raises(TargetTemplateError) as error:
            compile_target_template(source)

        assert str(error.value).startswith(message)
        assert "<template>" not in str(error.value)


FieldType = CustomField.FieldDataType
TargetType = OcrTemplateTarget.TargetType
ValueType = OcrTemplateZone.ValueType


class TestTypeZoneValue:
    """Tests for reading zone text as the zone's value type."""

    @pytest.mark.parametrize(
        ("value_type", "ocr_language", "text", "expected"),
        [
            (ValueType.TEXT, "deu", "1.234", "1.234"),
            (ValueType.TEXT, "deu", "\u00a0foo", "\u00a0foo"),
            (ValueType.TEXT, "deu", "", None),
            (ValueType.DATE, "deu", "Datum: 13.04.2026", date(2026, 4, 13)),
            (ValueType.NUMBER, "deu", "1.234,56", Decimal("1234.56")),
            (ValueType.NUMBER, "deu", "abc", None),
            (ValueType.MONEY, "deu", "1.234,5 EUR", Money(Decimal("1234.50"), "EUR")),
            (ValueType.MONEY, "eng", "12", Money(Decimal("12.00"), "")),
            (ValueType.MONEY, "deu", "Gesamtsumme inkl. MwSt. 1.234,56 EUR", None),
            (ValueType.BOOLEAN, "deu", "Ja", True),
            (ValueType.BOOLEAN, "deu", "nein", False),
        ],
    )
    def test_type_zone_value(
        self,
        value_type: str,
        ocr_language: str,
        text: str,
        expected: ZoneContextValue | None,
    ) -> None:
        """
        GIVEN:
            - A zone with a value type and an OCR language
        WHEN:
            - The zone's text is typed
        THEN:
            - The typed value is returned, or None when the text does not parse
        """
        zone = OcrTemplateZoneFactory.build(
            value_type=value_type,
            ocr_language=ocr_language,
        )

        value = type_zone_value(text, zone)

        assert value == expected
        # Decimals 12 and 12.00 are equal, but do not render alike
        assert str(value) == str(expected)


def _reading(
    name: str,
    value: ZoneContextValue | None = None,
    reason: ZoneOcrReason | None = None,
    *,
    value_type: str = ValueType.TEXT,
    ocr_language: str = "deu",
) -> ZoneReading:
    zone = OcrTemplateZoneFactory.build(
        name=name,
        value_type=value_type,
        ocr_language=ocr_language,
    )
    return ZoneReading(zone=zone, value=value, reason=reason)


def _target(field: str, template_text: str) -> OcrTemplateTarget:
    """An unsaved target without an OCR template, as a preview builds it."""
    if field in TargetType.values:
        return OcrTemplateTargetFactory.build(
            template=None,
            target=field,
            template_text=template_text,
        )
    return OcrTemplateTargetFactory.build(
        template=None,
        target=TargetType.CUSTOM_FIELD,
        custom_field=CustomFieldFactory.build(data_type=field),
        template_text=template_text,
    )


EMPTY_A = _reading("A", reason=ZoneOcrReason.NO_VALUE)


class TestEvaluateTarget:
    """Tests for rendering a target and converting it to its field's type."""

    @pytest.mark.parametrize(
        ("field", "template_text", "readings", "expected"),
        [
            pytest.param(
                FieldType.INT,
                '{{ zones["A"] }}',
                [_reading("A", "1.234")],
                1234,
                id="int-raw-text-uses-the-zone-locale",
            ),
            pytest.param(
                FieldType.INT,
                '{{ combine("", ["A"]) }}',
                [_reading("A", "1.234")],
                1234,
                id="int-combined-raw-text-uses-the-zone-locale",
            ),
            pytest.param(
                FieldType.FLOAT,
                "1.500",
                [],
                1.5,
                id="float-literal",
            ),
            pytest.param(
                FieldType.FLOAT,
                '{% if zones["K"] == "X" %}19.50{% endif %}',
                [_reading("K", "X")],
                19.5,
                id="float-literal-in-a-condition",
            ),
            pytest.param(
                FieldType.FLOAT,
                '{{ zones["A"] }}',
                [_reading("A", Decimal("1234.56"), value_type=ValueType.NUMBER)],
                1234.56,
                id="float-number-zone",
            ),
            pytest.param(
                FieldType.MONETARY,
                'EUR{{ zones["A"].amount }}',
                [_reading("A", Money(Decimal("1234.00")), value_type=ValueType.MONEY)],
                "EUR1234.00",
                id="monetary-literal-currency",
            ),
            pytest.param(
                FieldType.MONETARY,
                '{{ zones["A"].amount * 1.19 }}',
                [_reading("A", Money(Decimal("12.50")), value_type=ValueType.MONEY)],
                "14.88",
                id="monetary-computed-is-rounded-half-up",
            ),
            pytest.param(
                FieldType.MONETARY,
                "EUR1234",
                [],
                "EUR1234.00",
                id="monetary-literal-is-padded",
            ),
            pytest.param(
                FieldType.MONETARY,
                "EUR-0.001",
                [],
                "EUR0.00",
                id="monetary-has-no-negative-zero",
            ),
            pytest.param(
                FieldType.MONETARY,
                '{{ zones["A"] }}',
                [_reading("A", "1.234,56 EUR")],
                "EUR1234.56",
                id="monetary-raw-text",
            ),
            pytest.param(
                FieldType.DATE,
                '{{ zones["A"] }}',
                [_reading("A", date(2026, 4, 13), value_type=ValueType.DATE)],
                date(2026, 4, 13),
                id="date-zone",
            ),
            pytest.param(
                TargetType.CREATED,
                '{{ zones["A"] }}',
                [_reading("A", "13. April 2026")],
                date(2026, 4, 13),
                id="created-raw-text",
            ),
            pytest.param(
                FieldType.BOOL,
                '{{ zones["A"] }}',
                [_reading("A", True, value_type=ValueType.BOOLEAN)],  # noqa: FBT003
                True,
                id="boolean-zone",
            ),
            pytest.param(
                TargetType.ASN,
                'ASN {{ zones["A"] }}',
                [_reading("A", "42")],
                42,
                id="asn-keeps-digits",
            ),
            pytest.param(
                TargetType.ASN,
                '{{ zones["A"] }}',
                [_reading("A", Decimal("42.0"), value_type=ValueType.NUMBER)],
                42,
                id="asn-number-zone-with-decimals",
            ),
            pytest.param(
                TargetType.ASN,
                '{{ zones["A"].amount }}',
                [_reading("A", Money(Decimal("42.00")), value_type=ValueType.MONEY)],
                42,
                id="asn-money-amount",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ "x" * 200 }}',
                [],
                "x" * 128,
                id="title-is-cut",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"] }}',
                [_reading("A", "\u00a0foo")],
                "foo",
                id="title-raw-text-is-stripped",
            ),
            pytest.param(
                TargetType.TITLE,
                'Invoice {{ zones["A"] }}',
                [EMPTY_A],
                "Invoice ",
                id="title-with-an-empty-zone",
            ),
        ],
    )
    def test_evaluates_to(
        self,
        field: str,
        template_text: str,
        readings: list[ZoneReading],
        expected: object,
    ) -> None:
        """
        GIVEN:
            - An unsaved target for a field, and zone readings
        WHEN:
            - The target is evaluated
        THEN:
            - The update holds the rendered text converted to the field's type
        """
        evaluation = evaluate_target(_target(field, template_text), readings)

        assert evaluation.reason is None
        assert evaluation.update is not None
        assert evaluation.update.value == expected

    @pytest.mark.parametrize(
        ("field", "template_text", "readings", "reason"),
        [
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"] }}{{ zones["B"] }}',
                [_reading("A", "a"), _reading("B", None, ZoneOcrReason.REGEX_MISMATCH)],
                ZoneOcrReason.INCOMPLETE,
                id="failed-zone",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ combine("{A}", ["A", "B"]) }}',
                [_reading("A", "a"), _reading("B", None, ZoneOcrReason.REGEX_MISMATCH)],
                ZoneOcrReason.INCOMPLETE,
                id="failed-zone-which-is-listed-but-not-in-the-format",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"] }}',
                [EMPTY_A],
                ZoneOcrReason.NO_VALUE,
                id="empty-zone",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"]|datetime("%Y") }}',
                [EMPTY_A],
                ZoneOcrReason.NO_VALUE,
                id="empty-zone-whose-value-is-needed",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"]|localize_date("short", "en_US") }}',
                [EMPTY_A],
                ZoneOcrReason.NO_VALUE,
                id="empty-zone-passed-to-localize-date",
            ),
            pytest.param(
                TargetType.TITLE,
                '{{ zones["A"]|round }}',
                [EMPTY_A],
                ZoneOcrReason.NO_VALUE,
                id="empty-zone-passed-to-round",
            ),
            pytest.param(
                TargetType.TITLE,
                '{% if zones["K"] == "Y" %}x{% endif %}',
                [_reading("K", "X")],
                ZoneOcrReason.NO_VALUE,
                id="nothing-rendered",
            ),
            pytest.param(
                FieldType.INT,
                "1.5",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="int-fraction",
            ),
            pytest.param(
                FieldType.INT,
                "1E+1000000",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="int-huge-exponent",
            ),
            pytest.param(
                FieldType.FLOAT,
                "NaN",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="float-nan",
            ),
            pytest.param(
                FieldType.FLOAT,
                "9E+308",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="float-beyond-the-largest-float",
            ),
            pytest.param(
                FieldType.MONETARY,
                "EUR" + "9" * 30,
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="monetary-beyond-decimal-precision",
            ),
            pytest.param(
                FieldType.MONETARY,
                "1234567890123",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="monetary-rejected-by-the-field-validator",
            ),
            pytest.param(
                FieldType.DATE,
                "13.04.2026",
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="date-literal-must-be-iso",
            ),
            pytest.param(
                TargetType.ASN,
                '{{ "1" * 5000 }}',
                [],
                ZoneOcrReason.INVALID_VALUE,
                id="asn-with-more-digits-than-int-accepts",
            ),
            pytest.param(
                TargetType.ASN,
                '{{ zones["A"] }}',
                [_reading("A", Decimal("42.5"), value_type=ValueType.NUMBER)],
                ZoneOcrReason.INVALID_VALUE,
                id="asn-fraction",
            ),
            pytest.param(
                TargetType.ASN,
                '{{ zones["A"] }}',
                [_reading("A", Decimal("-5"), value_type=ValueType.NUMBER)],
                ZoneOcrReason.INVALID_VALUE,
                id="asn-negative",
            ),
        ],
    )
    def test_reports_reason(
        self,
        field: str,
        template_text: str,
        readings: list[ZoneReading],
        reason: ZoneOcrReason,
    ) -> None:
        """
        GIVEN:
            - An unsaved target which cannot produce a value for its field
        WHEN:
            - The target is evaluated
        THEN:
            - There is no update and the reason says why
        """
        evaluation = evaluate_target(_target(field, template_text), readings)

        assert evaluation.update is None
        assert evaluation.reason == reason

    @pytest.mark.parametrize(
        ("template_text", "readings"),
        [
            pytest.param(
                '{{ zones["A"]|datetime("%Y") }}',
                [_reading("A", "abc")],
                id="filter-error",
            ),
            pytest.param("{{ 1 / 0 }}", [], id="arithmetic-error"),
            pytest.param(
                '{{ zones["A"] }}{{ 1 / 0 }}',
                [EMPTY_A],
                id="arithmetic-error-beside-an-empty-zone",
            ),
            pytest.param('{{ zones["Gone"] }}', [], id="unknown-zone"),
            pytest.param("{{ zones.A }}", [], id="does-not-compile"),
        ],
    )
    def test_template_failure_has_an_error(
        self,
        template_text: str,
        readings: list[ZoneReading],
    ) -> None:
        """
        GIVEN:
            - An unsaved title target whose template cannot be rendered
        WHEN:
            - The target is evaluated
        THEN:
            - There is no update, and the template failure carries an error text
        """
        evaluation = evaluate_target(_target(TargetType.TITLE, template_text), readings)

        assert evaluation.update is None
        assert evaluation.reason == ZoneOcrReason.TEMPLATE_FAILED
        assert evaluation.error

    def test_raw_text_locale_comes_from_the_first_zone_in_zone_order(self) -> None:
        """
        GIVEN:
            - A German zone followed by an English zone
            - An integer target which combines them, naming the English one first
        WHEN:
            - The target is evaluated
        THEN:
            - The combined text is read with the German number format
        """
        target = _target(FieldType.INT, '{{ combine("{B}{A}", ["B", "A"]) }}')
        readings = [
            _reading("A", "1.234"),
            _reading("B", reason=ZoneOcrReason.NO_VALUE, ocr_language="eng"),
        ]

        evaluation = evaluate_target(target, readings)

        assert evaluation.update is not None
        assert evaluation.update.value == 1234

    def test_joined_raw_text_is_stripped_only_at_the_ends(self) -> None:
        """
        GIVEN:
            - Two text zones whose texts start with a no-break space
            - A title target which joins them without a format
        WHEN:
            - The texts are typed and the target is evaluated
        THEN:
            - Only the ends of the joined text are stripped, as in 3.6.x
        """
        zones = [OcrTemplateZoneFactory.build(name=name) for name in ("A", "B")]
        readings = [
            ZoneReading(zone=zone, value=type_zone_value("\u00a0foo", zone))
            for zone in zones
        ]

        evaluation = evaluate_target(
            _target(TargetType.TITLE, '{{ combine("", ["A", "B"]) }}'),
            readings,
        )

        assert evaluation.update is not None
        assert evaluation.update.value == "foo \u00a0foo"

    def test_target_without_a_custom_field_is_unassigned(self) -> None:
        """
        GIVEN:
            - A custom field target without a custom field
        WHEN:
            - The target is evaluated
        THEN:
            - There is no update and the target is reported as unassigned
        """
        evaluation = evaluate_target(_target(TargetType.CUSTOM_FIELD, "x"), [])

        assert evaluation.update is None
        assert evaluation.reason == ZoneOcrReason.UNASSIGNED


def _direct_target(
    source_zones: list[str],
    combine_format: str = "",
    field: str = TargetType.TITLE,
) -> OcrTemplateTarget:
    """An unsaved target naming its zones instead of having a template."""
    target = _target(field, "")
    target.source_zones = source_zones
    target.combine_format = combine_format
    return target


class TestEvaluateDirectTarget:
    """Targets which name their zones instead of having a template."""

    @pytest.mark.parametrize(
        ("target", "readings", "expected"),
        [
            pytest.param(
                _direct_target(["A"], field=FieldType.INT),
                [_reading("A", "1.234")],
                1234,
                id="raw-text-uses-the-zone-locale",
            ),
            pytest.param(
                _direct_target(["A", "B"]),
                [_reading("A", "a"), _reading("B", "b")],
                "a b",
                id="several-zones",
            ),
            pytest.param(
                _direct_target(["A", "B"], "{B} - {A}"),
                [_reading("A", "a"), _reading("B", "b")],
                "b - a",
                id="combine-format",
            ),
            pytest.param(
                _direct_target(['Q"\\\U0001f600'], 'a\r\n"{Q"\\\U0001f600}"'),
                [_reading('Q"\\\U0001f600', "x")],
                'a\r\n"x"',
                id="special-characters",
            ),
        ],
    )
    def test_evaluates_to(
        self,
        target: OcrTemplateTarget,
        readings: list[ZoneReading],
        expected: object,
    ) -> None:
        """
        GIVEN:
            - An unsaved direct target and zone readings
        WHEN:
            - The target is evaluated
        THEN:
            - The update holds the zone text converted to the field's type
        """
        evaluation = evaluate_target(target, readings)

        assert evaluation.reason is None
        assert evaluation.update is not None
        assert evaluation.update.value == expected

    @pytest.mark.parametrize(
        ("readings", "reason"),
        [
            pytest.param([EMPTY_A], ZoneOcrReason.NO_VALUE, id="empty-zone"),
            pytest.param(
                [_reading("A", None, ZoneOcrReason.REGEX_MISMATCH)],
                ZoneOcrReason.INCOMPLETE,
                id="failed-zone",
            ),
            pytest.param([], ZoneOcrReason.TEMPLATE_FAILED, id="unknown-zone"),
        ],
    )
    def test_reports_reason(
        self,
        readings: list[ZoneReading],
        reason: ZoneOcrReason,
    ) -> None:
        """
        GIVEN:
            - A direct target whose zone cannot provide a value
        WHEN:
            - The target is evaluated
        THEN:
            - There is no update and the reason says why
        """
        evaluation = evaluate_target(_direct_target(["A"]), readings)

        assert evaluation.update is None
        assert evaluation.reason == reason
