"""The extraction loop: success, Pine Logistics, repair, and the call limit."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest

from ledgerline.config import ABSOLUTE_MAX_MODEL_CALLS
from ledgerline.extractor import RETRY, STOP_BUDGET, STOP_VALID, extract_invoice

from .conftest import INVALID_JSON, PINE_JSON, FakeModel, invoice_json, read_log

REQUIRED_LOG_FIELDS = {
    "timestamp", "call_id", "run_id", "email_id", "attempt", "model", "prompt_version",
    "input_tokens", "output_tokens", "latency_ms", "stop_reason", "confidence", "needs_human_review",
}


def test_successful_extraction_uses_one_call(settings):
    fake = FakeModel([invoice_json()])
    result = extract_invoice("email text", settings, fake, email_id="clean")

    assert fake.calls == 1
    assert result.stop_reason == STOP_VALID
    assert result.invoice.total == Decimal("990.60")
    assert result.invoice.needs_human_review is False
    assert result.invoice.review_reason is None

    (record,) = read_log(settings)
    assert REQUIRED_LOG_FIELDS <= record.keys()
    assert record["email_id"] == "clean" and record["attempt"] == 1
    assert record["prompt_version"] == "extract_v1"
    assert (record["input_tokens"], record["output_tokens"]) == (11, 22)
    assert record["stop_reason"] == STOP_VALID


def test_prompt_is_loaded_from_the_file(settings):
    fake = FakeModel([invoice_json()])
    extract_invoice("email text", settings, fake)
    assert fake.messages_seen[0][0]["content"] == settings.prompt_file.read_text()


def test_pine_logistics_mismatch_is_flagged_and_amounts_are_kept(settings):
    fake = FakeModel([PINE_JSON])
    result = extract_invoice("pine email", settings, fake, email_id="pine")
    invoice = result.invoice

    # A mismatch is a business problem, not a schema problem: one call, no retry.
    assert fake.calls == 1
    assert result.stop_reason == STOP_VALID

    # The source amounts are unchanged.
    assert [item.line_total for item in invoice.line_items] == [Decimal("900.00"), Decimal("300.00")]
    assert invoice.subtotal == Decimal("1250.00")
    assert invoice.tax == Decimal("125.00")
    assert invoice.total == Decimal("1375.00")
    assert invoice.currency == "USD"

    assert invoice.needs_human_review is True
    assert "1,200.00" in invoice.review_reason
    assert "1,250.00" in invoice.review_reason
    assert read_log(settings)[0]["needs_human_review"] is True


def test_validation_error_is_sent_back_and_repaired(settings):
    fake = FakeModel([INVALID_JSON, invoice_json()])
    result = extract_invoice("email text", settings, fake, email_id="repair")

    assert fake.calls == 2
    assert result.stop_reason == STOP_VALID
    assert result.invoice is not None

    # The raw failed response is kept together with its validation errors.
    (failure,) = result.failures
    assert failure.raw_response == INVALID_JSON
    assert {error["loc"][0] for error in failure.validation_errors} == {"invoice_date", "currency"}

    # The second call received the failed response and the errors.
    second_call = fake.messages_seen[1]
    assert second_call[-2] == {"role": "assistant", "content": INVALID_JSON}
    assert "invoice_date" in second_call[-1]["content"]

    first, second = read_log(settings)
    assert first["stop_reason"] == RETRY and first["valid"] is False
    assert first["raw_response"] == INVALID_JSON and first["validation_errors"]
    assert first["confidence"] is None
    assert second["stop_reason"] == STOP_VALID and second["attempt"] == 2
    assert first["run_id"] == second["run_id"]


def test_non_json_response_is_a_validation_failure(settings):
    fake = FakeModel(["Sorry, I cannot read this email.", invoice_json()])
    result = extract_invoice("email text", settings, fake)
    assert fake.calls == 2 and result.stop_reason == STOP_VALID


@pytest.mark.parametrize("max_steps, expected_calls", [(1, 1), (2, 2), (3, 3), (10, 3), (1000, 3)])
def test_loop_cannot_exceed_the_call_budget(settings, max_steps, expected_calls):
    settings = dataclasses.replace(settings, max_steps=max_steps)
    fake = FakeModel([INVALID_JSON])  # never valid
    result = extract_invoice("email text", settings, fake, email_id="limit")

    assert fake.calls == expected_calls <= ABSOLUTE_MAX_MODEL_CALLS
    assert result.stop_reason == STOP_BUDGET
    assert result.invoice is None
    assert len(result.failures) == expected_calls

    records = read_log(settings)
    assert len(records) == expected_calls
    assert records[-1]["stop_reason"] == STOP_BUDGET
