import json
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from babel.numbers import is_currency
from pydantic import BaseModel
from pydantic import Field
from pydantic import OnErrorOmit
from pydantic import WithJsonSchema
from pydantic import field_validator

from documents.models import CustomField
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

    @property
    def definitions(self) -> str:
        return json.dumps(
            [
                {
                    "id": f.pk,
                    "name": f.name,
                    "type": f.data_type,
                    "description": f.description,
                }
                for f in self.fields.values()
            ],
            ensure_ascii=False,
        )

    def validate(
        self,
        entries: list[FieldValue],
    ) -> dict[int, dict[str, str | int | float]]:
        values = {}
        for entry in entries:
            field = self.fields.get(entry.field)
            quote = entry.quote.strip()
            if not field or not quote or quote not in self.content:
                continue
            value = _convert(field.data_type, entry.value)
            if value is not None:
                values[entry.field] = {"value": value, "quote": quote}
        return values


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
