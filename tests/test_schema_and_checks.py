"""Schema validation and business checks are separate."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from ledgerline.checks import apply_business_checks
from ledgerline.extractor import validate_response

from .conftest import PINE_JSON, invoice_json


def test_inconsistent_arithmetic_is_still_schema_valid():
    invoice = validate_response(PINE_JSON)  # no ValidationError
    assert invoice.subtotal == Decimal("1250.00")


def test_amounts_are_decimal_not_float():
    invoice = validate_response(invoice_json())
    assert isinstance(invoice.total, Decimal)
    assert invoice.subtotal + invoice.tax == invoice.total  # exact, no float error


def test_missing_information_is_explicit_null_and_goes_to_review():
    raw = invoice_json(invoice_number=None, invoice_date=None, subtotal=None, tax=None)
    invoice = apply_business_checks(validate_response(raw), 0.7)
    assert invoice.invoice_number is None and invoice.invoice_date is None
    assert invoice.needs_human_review is True
    assert "invoice_number" in invoice.review_reason


def test_a_missing_key_is_a_schema_error():
    with pytest.raises(ValidationError):
        validate_response('{"supplier_name": "Only this field"}')


def test_review_without_a_reason_is_a_schema_error():
    with pytest.raises(ValidationError):
        validate_response(invoice_json(needs_human_review=True, review_reason=None))


def test_low_confidence_goes_to_review():
    invoice = apply_business_checks(validate_response(invoice_json(confidence=0.4)), 0.7)
    assert invoice.needs_human_review is True
    assert "confidence" in invoice.review_reason.lower()
