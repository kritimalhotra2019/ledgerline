"""The Invoice schema. This file checks structure only.

Arithmetic is deliberately NOT checked here. An invoice whose numbers do not
add up is still a valid extracted object; ledgerline/checks.py flags it for
human review instead.

Every field is required but most are nullable, so information that is missing
from the email must be written as an explicit null.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_name: str | None
    invoice_number: str | None
    invoice_date: date | None = Field(description="ISO format YYYY-MM-DD")
    currency: str | None = Field(pattern=r"^[A-Z]{3}$", description="ISO 4217 code, e.g. USD")
    line_items: list[LineItem]
    subtotal: Decimal | None = Field(description="As stated in the email, never recomputed")
    tax: Decimal | None
    total: Decimal | None
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool
    review_reason: str | None

    @model_validator(mode="after")
    def _review_needs_a_reason(self) -> "Invoice":
        if self.needs_human_review and not (self.review_reason or "").strip():
            raise ValueError("review_reason is required when needs_human_review is true")
        return self
