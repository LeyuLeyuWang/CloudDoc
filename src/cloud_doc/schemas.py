import re
from datetime import date
from decimal import Decimal
from typing import Annotated

from iso4217 import Currency
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer


def decimal_string(value):
    if not isinstance(value, str) or not re.fullmatch(r"-?\d{1,18}(\.\d{1,8})?", value):
        raise ValueError("Expected a finite decimal string")
    return Decimal(value)


def iso_date(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return value


def currency_code(value):
    Currency(value)
    return value


Number = Annotated[
    Decimal,
    BeforeValidator(decimal_string),
    PlainSerializer(lambda value: format(value, "f"), return_type=str, when_used="json"),
]
Text = Annotated[str, Field(min_length=1, max_length=512)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LineItem(StrictModel):
    description: Text | None
    quantity: Number | None
    unit_price: Number | None
    amount: Number | None


class Invoice(StrictModel):
    invoice_number: Text | None
    vendor_name: Text | None
    invoice_date: Annotated[str, AfterValidator(iso_date)] | None
    currency: Annotated[str, AfterValidator(currency_code)] | None
    subtotal: Number | None
    tax: Number | None
    total: Number | None
    line_items: list[LineItem] = Field(max_length=100)
