"""CONTROLLED TEST of the validation-failure path. No model is called.

    uv run python scripts/demo_validation_failure.py

A scripted fake model replaces Ollama. It gives fixed responses so that the
failure path runs every time:

  Scenario A (repair):  call 1 is invalid, call 2 is valid  -> stops at 2 calls.
  Scenario B (budget):  every call is invalid, LEDGERLINE_MAX_STEPS is set
                        to 10                                 -> stops at 3 calls.

The records go to logs/controlled_validation_failure.jsonl, NOT to
logs/latest.jsonl. Each record has "controlled_test": true, the model name
"CONTROLLED-FAKE-MODEL", and null token counts and timings, because no real
model call happened.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ledgerline.config import load_settings  # noqa: E402
from ledgerline.extractor import extract_invoice  # noqa: E402
from ledgerline.ollama_client import ModelReply  # noqa: E402

LOG_FILE = ROOT / "logs" / "controlled_validation_failure.jsonl"
FAKE_MODEL = "CONTROLLED-FAKE-MODEL"

VALID = json.dumps({
    "supplier_name": "Pine Logistics", "invoice_number": "PL-7781", "invoice_date": "2026-12-01",
    "currency": "USD",
    "line_items": [
        {"description": "Freight, Chicago to Dallas", "quantity": "1", "unit_price": "900.00", "line_total": "900.00"},
        {"description": "Warehouse handling", "quantity": "2", "unit_price": "150.00", "line_total": "300.00"},
    ],
    "subtotal": "1250.00", "tax": "125.00", "total": "1375.00",
    "confidence": 0.9, "needs_human_review": False, "review_reason": None,
})
# Invalid on purpose: bad date, lower-case currency, text in an amount, no "total".
INVALID = json.dumps({
    "supplier_name": "Pine Logistics", "invoice_number": "PL-7781", "invoice_date": "December 1st",
    "currency": "usd", "line_items": [], "subtotal": "about 1250", "tax": "125.00",
    "confidence": 0.9, "needs_human_review": False, "review_reason": None,
})


class ScriptedFakeModel:
    def __init__(self, responses: list[str]):
        self.responses = responses
        self.calls = 0

    def list_models(self) -> list[str]:
        return [FAKE_MODEL]

    def chat(self, model, messages, json_schema) -> ModelReply:
        text = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        return ModelReply(text=text, input_tokens=None, output_tokens=None,
                          latency_ms=None, model_duration_ms=None, done_reason=None)


def run(name: str, responses: list[str], max_steps: int) -> None:
    settings = dataclasses.replace(load_settings(), ollama_model=FAKE_MODEL, max_steps=max_steps, log_file=LOG_FILE)
    fake = ScriptedFakeModel(responses)
    email = (ROOT / "samples" / "emails" / "05_pine_logistics_subtotal_mismatch.txt").read_text()
    result = extract_invoice(email, settings, fake, email_id=name,
                             extra_log_fields={"controlled_test": True})
    print(f"\n[CONTROLLED TEST, NO MODEL CALL] {name}")
    print(f"  configured max steps: {max_steps}   call budget: {settings.call_budget}")
    print(f"  fake model calls: {fake.calls}   stop reason: {result.stop_reason}")
    for failure in result.failures:
        print(f"  attempt {failure.attempt} failed with {len(failure.validation_errors)} validation errors:")
        for error in failure.validation_errors:
            print(f"    - {'.'.join(str(part) for part in error['loc']) or '(object)'}: {error['msg']}")
    if result.invoice:
        print(f"  final object: valid, needs_human_review={result.invoice.needs_human_review}")
        print(f"  review_reason: {result.invoice.review_reason}")
    assert fake.calls <= 3, "The loop exceeded the absolute maximum of three calls"


def main() -> None:
    LOG_FILE.parent.mkdir(exist_ok=True)
    LOG_FILE.write_text("")
    run("controlled-A-repair", [INVALID, VALID], max_steps=3)
    run("controlled-B-budget", [INVALID], max_steps=10)
    print(f"\nRecords (raw failed responses and validation errors): {LOG_FILE}")


if __name__ == "__main__":
    main()
