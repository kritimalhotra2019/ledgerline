"""Shared test helpers. The tests never call Ollama: they use a scripted fake."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from ledgerline.config import load_settings
from ledgerline.ollama_client import ModelReply

ROOT = Path(__file__).resolve().parent.parent
FAKE_MODEL = "fake-model"


class FakeModel:
    """Returns the given responses in order and counts the calls."""

    def __init__(self, responses: list[str]):
        self.responses = responses
        self.calls = 0
        self.messages_seen: list[list[dict]] = []

    def list_models(self) -> list[str]:
        return [FAKE_MODEL]

    def chat(self, model, messages, json_schema) -> ModelReply:
        self.messages_seen.append([dict(message) for message in messages])
        text = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        return ModelReply(text=text, input_tokens=11, output_tokens=22,
                          latency_ms=3.0, model_duration_ms=2.0, done_reason="stop")


def invoice_json(**changes) -> str:
    data = {
        "supplier_name": "Harbour Office Supplies Ltd",
        "invoice_number": "INV-2026-0412",
        "invoice_date": "2026-11-18",
        "currency": "GBP",
        "line_items": [
            {"description": "A4 copier paper (box)", "quantity": 20, "unit_price": 24.50, "line_total": 490.00},
            {"description": "Black toner cartridge", "quantity": 4, "unit_price": 62.00, "line_total": 248.00},
            {"description": "Desk organiser", "quantity": 10, "unit_price": 8.75, "line_total": 87.50},
        ],
        "subtotal": 825.50, "tax": 165.10, "total": 990.60,
        "confidence": 0.95, "needs_human_review": False, "review_reason": None,
    }
    data.update(changes)
    return json.dumps(data)


# What a correct extraction of the Pine Logistics email looks like: the model
# copies the source amounts and does not notice the mismatch itself.
PINE_JSON = invoice_json(
    supplier_name="Pine Logistics", invoice_number="PL-7781", invoice_date="2026-12-01", currency="USD",
    line_items=[
        {"description": "Freight, Chicago to Dallas", "quantity": 1, "unit_price": "900.00", "line_total": "900.00"},
        {"description": "Warehouse handling", "quantity": 2, "unit_price": "150.00", "line_total": "300.00"},
    ],
    subtotal="1250.00", tax="125.00", total="1375.00",
)

INVALID_JSON = invoice_json(invoice_date="18th of November", currency="pounds")


@pytest.fixture
def settings(tmp_path):
    return dataclasses.replace(
        load_settings(),
        ollama_model=FAKE_MODEL,
        max_steps=3,
        review_confidence_threshold=0.7,
        prompt_file=ROOT / "prompts" / "extract_v1.md",
        log_file=tmp_path / "latest.jsonl",
    )


def read_log(settings) -> list[dict]:
    return [json.loads(line) for line in settings.log_file.read_text().splitlines()]
