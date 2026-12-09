"""The two HTTP endpoints."""

from __future__ import annotations

import dataclasses

from fastapi.testclient import TestClient

from ledgerline.app import create_app
from ledgerline.schema import Invoice

from .conftest import INVALID_JSON, PINE_JSON, FakeModel, invoice_json


def test_health_returns_ok_without_calling_the_model(settings):
    fake = FakeModel([invoice_json()])
    response = TestClient(create_app(settings, fake)).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert fake.calls == 0


def test_ask_returns_a_schema_valid_invoice(settings):
    fake = FakeModel([invoice_json()])
    response = TestClient(create_app(settings, fake)).post("/ask", json={"email": "invoice email", "email_id": "e1"})
    assert response.status_code == 200
    invoice = Invoice.model_validate_json(response.text)
    assert invoice.supplier_name == "Harbour Office Supplies Ltd"
    assert response.headers["X-Ledgerline-Stop-Reason"] == "valid_object"
    assert response.headers["X-Ledgerline-Model-Calls"] == "1"


def test_ask_pine_logistics_keeps_amounts_and_requires_review(settings):
    fake = FakeModel([PINE_JSON])
    body = TestClient(create_app(settings, fake)).post("/ask", json={"email": "pine email"}).json()
    assert body["subtotal"] == "1250.00" and body["tax"] == "125.00" and body["total"] == "1375.00"
    assert [item["line_total"] for item in body["line_items"]] == ["900.00", "300.00"]
    assert body["needs_human_review"] is True
    assert "1,200.00" in body["review_reason"] and "1,250.00" in body["review_reason"]


def test_ask_returns_422_with_failures_when_the_budget_is_used(settings):
    fake = FakeModel([INVALID_JSON])
    response = TestClient(create_app(settings, fake)).post("/ask", json={"email": "invoice email"})
    assert response.status_code == 422
    body = response.json()
    assert body["stop_reason"] == "budget_exhausted"
    assert body["model_calls"] == 3 == fake.calls
    assert body["failures"][0]["raw_response"] == INVALID_JSON


def test_ask_rejects_an_empty_email(settings):
    fake = FakeModel([invoice_json()])
    response = TestClient(create_app(settings, fake)).post("/ask", json={"email": ""})
    assert response.status_code == 422
    assert fake.calls == 0


def test_ask_reports_installed_models_when_the_model_is_not_set(settings):
    fake = FakeModel([invoice_json()])
    app = create_app(dataclasses.replace(settings, ollama_model=None), fake)
    response = TestClient(app).post("/ask", json={"email": "invoice email"})
    assert response.status_code == 503
    assert response.json()["installed_models"] == ["fake-model"]
    assert fake.calls == 0
