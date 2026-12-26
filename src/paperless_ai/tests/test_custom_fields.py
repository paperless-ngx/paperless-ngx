import pytest

from documents.models import CustomField
from paperless_ai.custom_fields import CustomFieldClassifierSchema
from paperless_ai.custom_fields import FieldExtraction
from paperless_ai.custom_fields import FieldValue


def test_malformed_fields_do_not_discard_classification():
    parsed = CustomFieldClassifierSchema.model_validate(
        {"title": "Bill", "custom_fields": 42},
    )
    assert parsed.title == "Bill"
    assert parsed.custom_fields == []


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("date", "2026-02-30"),
        ("integer", "2147483648"),
        ("integer", "1.2"),
        ("float", "NaN"),
        ("monetary", "ZZZ100.00"),
        ("monetary", "EUR12"),
        ("string", "  "),
    ],
)
def test_invalid_field_value(kind, value):
    field = CustomField(pk=1, data_type=kind)
    extraction = FieldExtraction({1: field}, "Amount")
    parsed = CustomFieldClassifierSchema.model_validate(
        {
            "title": "Bill",
            "custom_fields": [{"field": 1, "quote": "Amount", "value": value}],
        },
    )
    assert extraction.validate(parsed.custom_fields) == {}


@pytest.mark.parametrize(
    ("currency", "quote", "value", "expected"),
    [
        ("USD", "Total $42.00", "42.00", "USD42.00"),
        ("USD", "Total $42.00", 42, "USD42.00"),
        ("EUR", "Total 42.00", "42.00", "EUR42.00"),
        ("USD", "Total EUR42.00", "EUR42.00", "EUR42.00"),
        ("USD", "Total EUR42.00", "42.00", None),
        ("USD", "Total €42.00", "42.00", None),
        ("USD", "Total $142.00", "42.00", None),
        (None, "Total $42.00", "42.00", None),
        ("USD", "Total $1,234.50", "1234.50", "USD1234.50"),
        ("EUR", "Summe 1.234,50 €", "1234.50", "EUR1234.50"),
        ("EUR", "Total 1 234,50 €", "1234.50", "EUR1234.50"),
        ("USD", "Total $261", "261", "USD261.00"),
        ("USD", "Refund -5.00", "-5.00", "USD-5.00"),
        ("USD", "Total $261.00", "USD 261.00", "USD261.00"),
        ("USD", "Total $261.50", "261", None),
        ("USD", "Total $261,000", "261", None),
        ("USD", "Total $1,234.50", "234.50", None),
    ],
)
def test_monetary_default_currency(currency, quote, value, expected):
    field = CustomField(
        pk=1,
        data_type="monetary",
        extra_data={"default_currency": currency},
    )
    extraction = FieldExtraction({1: field}, quote)
    parsed = CustomFieldClassifierSchema.model_validate(
        {
            "title": "Receipt",
            "custom_fields": [{"field": 1, "quote": quote, "value": value}],
        },
    )
    result = extraction.validate(parsed.custom_fields)
    assert result == ({1: {"quote": quote, "value": expected}} if expected else {})


@pytest.mark.parametrize(
    ("content", "quote", "expected"),
    [
        ("TOTAL\n$42.00", "TOTAL $42.00", True),
        ("TOTAL    $42.00", "TOTAL $42.00", True),
        ("TOTAL $42.00", "TOTAL\n$42.00", True),
        ("TOTAL $43.00", "TOTAL $42.00", False),
    ],
)
def test_quote_ignores_whitespace_differences(content, quote, expected):
    field = CustomField(pk=1, data_type="monetary")
    entry = FieldValue(field=1, quote=quote, value="USD42.00")
    result = FieldExtraction({1: field}, content).validate([entry])
    assert result == (
        {1: {"quote": "TOTAL $42.00", "value": "USD42.00"}} if expected else {}
    )
