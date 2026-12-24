import pytest

from documents.models import CustomField
from paperless_ai.custom_fields import CustomFieldClassifierSchema
from paperless_ai.custom_fields import FieldExtraction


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
