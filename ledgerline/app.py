"""The HTTP service.

    GET  /health  -> {"status": "ok"}        (never calls the model)
    POST /ask     -> a schema-valid Invoice  (body: {"email": "...", "email_id": "optional"})

Start it with:  uv run uvicorn ledgerline.app:app --port 8000
"""

from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import Settings, load_settings
from .extractor import STOP_MODEL_ERROR, STOP_VALID, extract_invoice
from .ollama_client import ModelClient, ModelError, OllamaClient
from .schema import Invoice

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


class AskRequest(BaseModel):
    email: str = Field(min_length=1, description="The full text of the invoice email")
    email_id: str | None = Field(default=None, description="Your identifier for this email; it appears in the log")


def create_app(settings: Settings | None = None, client: ModelClient | None = None) -> FastAPI:
    settings = settings or load_settings()
    client = client or OllamaClient(
        host=settings.ollama_host,
        max_output_tokens=settings.max_output_tokens,
        temperature=settings.temperature,
        think=settings.think,
        timeout=settings.timeout_seconds,
    )
    app = FastAPI(title="Ledgerline", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # A plain "def" endpoint runs in a worker thread, so a slow model call
    # does not block /health.
    @app.post("/ask", response_model=Invoice)
    def ask(request: AskRequest, response: Response):
        try:
            installed = client.list_models()
        except ModelError as error:
            return JSONResponse(status_code=502, content={"error": str(error)})

        if not settings.ollama_model:
            return JSONResponse(status_code=503, content={
                "error": "OLLAMA_MODEL is not set. Set it to one of the installed models.",
                "installed_models": installed,
            })
        if settings.ollama_model not in installed:
            return JSONResponse(status_code=503, content={
                "error": f"The model '{settings.ollama_model}' is not installed in Ollama.",
                "installed_models": installed,
            })

        result = extract_invoice(request.email, settings, client, email_id=request.email_id)
        headers = {
            "X-Ledgerline-Run-Id": result.run_id,
            "X-Ledgerline-Model-Calls": str(result.model_calls),
            "X-Ledgerline-Stop-Reason": result.stop_reason,
        }

        if result.stop_reason == STOP_VALID and result.invoice is not None:
            response.headers.update(headers)
            return result.invoice

        status = 502 if result.stop_reason == STOP_MODEL_ERROR else 422
        return JSONResponse(status_code=status, headers=headers, content={
            "error": result.error or "No schema-valid invoice was produced within the call budget.",
            "stop_reason": result.stop_reason,
            "model_calls": result.model_calls,
            "failures": [asdict(failure) for failure in result.failures],
        })

    return app


app = create_app()
