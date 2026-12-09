"""A small client for the local Ollama HTTP API.

Token counts and durations are copied from the Ollama response. If Ollama
does not report a number, the value stays None. Nothing is estimated.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx


class ModelError(RuntimeError):
    """Ollama could not be reached, or it returned an error."""


@dataclass
class ModelReply:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float | None
    model_duration_ms: float | None
    done_reason: str | None


class ModelClient(Protocol):
    """Anything with these two methods can replace Ollama (the tests use a fake)."""

    def list_models(self) -> list[str]: ...

    def chat(self, model: str, messages: list[dict[str, str]], json_schema: dict[str, Any]) -> ModelReply: ...


class OllamaClient:
    def __init__(self, host: str, max_output_tokens: int, temperature: float, think: bool | None, timeout: float):
        self._host = host
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._think = think
        self._timeout = timeout

    def list_models(self) -> list[str]:
        try:
            response = httpx.get(f"{self._host}/api/tags", timeout=10)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ModelError(f"Cannot reach Ollama at {self._host}: {error}") from error
        return [entry["name"] for entry in response.json().get("models", [])]

    def chat(self, model: str, messages: list[dict[str, str]], json_schema: dict[str, Any]) -> ModelReply:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": json_schema,
            "options": {"num_predict": self._max_output_tokens, "temperature": self._temperature},
        }
        if self._think is not None:
            payload["think"] = self._think

        started = time.perf_counter()
        try:
            response = httpx.post(f"{self._host}/api/chat", json=payload, timeout=self._timeout)
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise ModelError(f"Ollama returned {error.response.status_code}: {error.response.text}") from error
        except httpx.HTTPError as error:
            raise ModelError(f"Cannot reach Ollama at {self._host}: {error}") from error
        latency_ms = (time.perf_counter() - started) * 1000

        body = response.json()
        total_duration = body.get("total_duration")  # nanoseconds, measured by Ollama
        return ModelReply(
            text=body.get("message", {}).get("content", ""),
            input_tokens=body.get("prompt_eval_count"),
            output_tokens=body.get("eval_count"),
            latency_ms=round(latency_ms, 1),
            model_duration_ms=round(total_duration / 1e6, 1) if total_duration is not None else None,
            done_reason=body.get("done_reason"),
        )
