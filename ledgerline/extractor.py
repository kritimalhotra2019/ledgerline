"""The extraction loop.

    call the model -> validate with Pydantic -> valid?  stop
                                             -> invalid? send the errors back

The loop stops immediately when a valid object arrives, or when the call
budget is used. The budget is min(LEDGERLINE_MAX_STEPS, 3).
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from .call_log import write_call_record
from .checks import apply_business_checks
from .config import Settings
from .ollama_client import ModelClient, ModelError
from .schema import Invoice

logger = logging.getLogger("ledgerline")

STOP_VALID = "valid_object"
STOP_BUDGET = "budget_exhausted"
STOP_MODEL_ERROR = "model_error"
RETRY = "retry_after_validation_error"  # the loop continues, this is not a stop


@dataclass
class FailedAttempt:
    attempt: int
    raw_response: str
    validation_errors: list[dict[str, Any]]


@dataclass
class ExtractionResult:
    run_id: str
    email_id: str
    stop_reason: str
    model_calls: int
    invoice: Invoice | None = None
    failures: list[FailedAttempt] = field(default_factory=list)
    error: str | None = None


def load_prompt(settings: Settings) -> str:
    return settings.prompt_file.read_text(encoding="utf-8")


def validate_response(raw: str) -> Invoice:
    """Parse the model text and validate it. Raises ValidationError if it is wrong.

    Numbers are parsed as Decimal, not float, so amounts keep their exact value.
    """
    try:
        data = json.loads(raw, parse_float=Decimal)
    except json.JSONDecodeError:
        # Let Pydantic produce the error so that all failures have one format.
        return Invoice.model_validate_json(raw)
    return Invoice.model_validate(data)


def _error_list(error: ValidationError) -> list[dict[str, Any]]:
    return json.loads(error.json(include_url=False, include_context=False, include_input=False))


def _correction_message(errors: list[dict[str, Any]]) -> str:
    return (
        "Your previous response failed validation against the Invoice schema.\n"
        f"Validation errors:\n{json.dumps(errors, indent=2)}\n\n"
        "Return the complete corrected JSON object only. Correct only these errors. "
        "Do not change any amount that you copied from the email."
    )


def extract_invoice(
    email_text: str,
    settings: Settings,
    client: ModelClient,
    email_id: str | None = None,
    extra_log_fields: dict[str, Any] | None = None,
) -> ExtractionResult:
    run_id = uuid.uuid4().hex[:12]
    email_id = email_id or f"email-{run_id}"
    budget = settings.call_budget
    model = settings.ollama_model or ""
    schema = Invoice.model_json_schema()
    messages = [
        {"role": "system", "content": load_prompt(settings)},
        {"role": "user", "content": email_text},
    ]
    result = ExtractionResult(run_id=run_id, email_id=email_id, stop_reason=STOP_BUDGET, model_calls=0)

    for attempt in range(1, budget + 1):
        record: dict[str, Any] = {
            "call_id": f"{run_id}-{attempt}",
            "run_id": run_id,
            "email_id": email_id,
            "attempt": attempt,
            "call_budget": budget,
            "model": model,
            "prompt_version": settings.prompt_version,
            **(extra_log_fields or {}),
        }

        try:
            reply = client.chat(model, messages, schema)
        except ModelError as error:
            result.model_calls = attempt
            result.stop_reason = STOP_MODEL_ERROR
            result.error = str(error)
            write_call_record(settings.log_file, {
                **record, "input_tokens": None, "output_tokens": None, "latency_ms": None,
                "model_duration_ms": None, "model_done_reason": None, "valid": False,
                "stop_reason": STOP_MODEL_ERROR, "confidence": None, "needs_human_review": None,
                "error": str(error),
            })
            return result

        result.model_calls = attempt
        record.update({
            "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens,
            "latency_ms": reply.latency_ms,
            "model_duration_ms": reply.model_duration_ms,
            "model_done_reason": reply.done_reason,
        })

        try:
            extracted = validate_response(reply.text)
        except ValidationError as error:
            errors = _error_list(error)
            result.failures.append(FailedAttempt(attempt, reply.text, errors))
            stop_reason = STOP_BUDGET if attempt == budget else RETRY
            logger.warning("Validation failed: email=%s attempt=%d/%d errors=%s", email_id, attempt, budget, errors)
            write_call_record(settings.log_file, {
                **record, "valid": False, "stop_reason": stop_reason,
                "confidence": None, "needs_human_review": None,
                "raw_response": reply.text, "validation_errors": errors,
            })
            messages.append({"role": "assistant", "content": reply.text})
            messages.append({"role": "user", "content": _correction_message(errors)})
            continue

        invoice = apply_business_checks(extracted, settings.review_confidence_threshold)
        result.invoice = invoice
        result.stop_reason = STOP_VALID
        write_call_record(settings.log_file, {
            **record, "valid": True, "stop_reason": STOP_VALID,
            "confidence": invoice.confidence, "needs_human_review": invoice.needs_human_review,
        })
        return result  # stop immediately: no more model calls

    return result
