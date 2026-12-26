import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated

from babel.numbers import get_currency_symbol
from babel.numbers import is_currency
from pydantic import BaseModel
from pydantic import Field
from pydantic import OnErrorOmit
from pydantic import WithJsonSchema
from pydantic import field_validator

from documents.models import CustomField
from documents.models import Document
from paperless_ai.base_model import DocumentClassifierSchema

Type = CustomField.FieldDataType


class FieldValue(BaseModel):
    field: int = Field(strict=True)
    quote: str = Field(max_length=256)
    value: str = Field(coerce_numbers_to_str=True, max_length=128)


# Inline the item schema for providers without $ref support. A malformed
# extraction must never invalidate the rest of the classification.
FieldItem = Annotated[FieldValue, WithJsonSchema(FieldValue.model_json_schema())]


class CustomFieldClassifierSchema(DocumentClassifierSchema):
    """Classification and custom field suggestions for a single document."""

    custom_fields: list[OnErrorOmit[FieldItem]] = Field(default_factory=list)

    @field_validator("custom_fields", mode="before")
    @classmethod
    def _as_list(cls, value: object) -> list:
        return value if isinstance(value, list) else []


@dataclass
class FieldExtraction:
    fields: dict[int, CustomField]
    content: str

    @classmethod
    def for_document(cls, document: Document) -> "FieldExtraction | None":
        fields = (
            CustomField.objects.filter(
                ai_suggestions=True,
                data_type__in=CustomField.AI_SUGGESTION_TYPES,
            )
            .order_by("pk")
            .in_bulk()
        )
        if not fields:
            return None
        for instance in document.custom_fields.filter(
            field_id__in=fields,
        ).select_related("field"):
            if instance.value not in (None, ""):
                fields.pop(instance.field_id, None)
        content = document.get_effective_content() or ""
        return cls(fields, content) if fields and content.strip() else None

    @property
    def definitions(self) -> str:
        definitions = []
        for field in self.fields.values():
            definition = {
                "id": field.pk,
                "name": field.name,
                "type": field.data_type,
                "description": field.description,
            }
            if field.data_type == Type.MONETARY:
                definition["default_currency"] = _default_currency(field)
            definitions.append(definition)
        return json.dumps(definitions, ensure_ascii=False)

    def validate(
        self,
        entries: list[FieldValue],
    ) -> dict[int, dict[str, str | int | float]]:
        values = {}
        # Dont let extra whitespace break detection
        content = _collapse_whitespace(self.content)
        for entry in entries:
            field = self.fields.get(entry.field)
            quote = _collapse_whitespace(entry.quote)
            if not field or not quote or quote not in content:
                continue
            raw = entry.value.strip()
            if field.data_type == Type.MONETARY:
                raw = _normalize_money(field, raw, quote)
            value = _convert(field.data_type, raw)
            if value is not None:
                values[entry.field] = {"value": value, "quote": quote}
        return values


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def _default_currency(field: CustomField) -> str:
    return ((field.extra_data or {}).get("default_currency") or "").upper()


def _quotes_amount(amount: Decimal, quote: str) -> bool:
    """Match an amount in the quote regardless of its separators."""
    whole, cents = f"{abs(amount):,.2f}".split(".")
    whole = whole.replace(",", r"[.,'\u2019 ]?")
    optional = "?" if cents == "00" else ""
    sign = "-" if amount < 0 else ""
    pattern = rf"(?<![\d.,-]){sign}{whole}(?:[.,]{cents}){optional}(?![.,]?\d)"
    return re.search(pattern, quote) is not None


def _normalize_money(field: CustomField, value: str, quote: str) -> str:
    """Use the configured currency for a bare amount supported by the quote."""
    value = re.sub(r"^([A-Z]{3})\s+", r"\1", value)
    currency = _default_currency(field)
    if not is_currency(currency) or not re.fullmatch(
        r"-?[0-9]{1,10}(?:\.[0-9]{1,2})?",
        value,
    ):
        return value
    # Numeric JSON loses trailing zeros. Only infer a code for a matching amount.
    amount = Decimal(value)
    if not _quotes_amount(amount, quote):
        return value
    symbol = get_currency_symbol(currency, locale="en")
    if any(unicodedata.category(c) == "Sc" and c not in symbol for c in quote):
        return value
    if any(
        is_currency(code) and code != currency
        for code in re.findall(r"(?<![A-Z])[A-Z]{3}(?![A-Z])", quote)
    ):
        return value
    return f"{currency}{amount:.2f}"


def _convert(kind: str, value: str) -> str | int | float | None:
    text = value.strip()
    if not text:
        return None
    if kind == Type.STRING:
        return text
    if (
        kind == Type.MONETARY
        and re.fullmatch(r"[A-Z]{3}-?[0-9]{1,10}\.[0-9]{2}", text)
        and is_currency(text[:3])
    ):
        return text
    if kind == Type.INT and re.fullmatch(r"-?[0-9]+", text):
        number = int(text)
        if -(2**31) <= number < 2**31:
            return number
    if (
        kind == Type.FLOAT
        and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text)
        and math.isfinite(float(text))
    ):
        return float(text)
    if kind == Type.DATE:
        try:
            if date.fromisoformat(text).isoformat() == text:
                return text
        except ValueError:
            return None
    return None
