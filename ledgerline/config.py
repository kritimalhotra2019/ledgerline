"""All configuration comes from environment variables (see .env.example).

Nothing here assumes that a particular model is installed: OLLAMA_MODEL has
no default, and the service reports a clear error if it is unset.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# The assignment sets an absolute maximum of three model calls per email.
# LEDGERLINE_MAX_STEPS can lower this number but can never raise it.
ABSOLUTE_MAX_MODEL_CALLS = 3


@dataclass(frozen=True)
class Settings:
    ollama_host: str
    ollama_model: str | None
    max_output_tokens: int
    max_steps: int
    temperature: float
    think: bool | None
    timeout_seconds: float
    review_confidence_threshold: float
    prompt_file: Path
    log_file: Path

    @property
    def prompt_version(self) -> str:
        """The prompt version is the prompt file name, for example extract_v1."""
        return self.prompt_file.stem

    @property
    def call_budget(self) -> int:
        """The number of model calls allowed for one email."""
        return max(1, min(self.max_steps, ABSOLUTE_MAX_MODEL_CALLS))


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _optional_bool(value: str | None) -> bool | None:
    if value is None or value.strip() == "":
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _host(value: str) -> str:
    value = value.strip().rstrip("/")
    return value if "://" in value else f"http://{value}"


def load_settings() -> Settings:
    """Read the settings from the environment (and from .env if it exists)."""
    load_dotenv(PROJECT_ROOT / ".env")
    env = os.environ
    return Settings(
        ollama_host=_host(env.get("OLLAMA_HOST", "http://127.0.0.1:11434")),
        ollama_model=(env.get("OLLAMA_MODEL") or "").strip() or None,
        max_output_tokens=int(env.get("LEDGERLINE_MAX_OUTPUT_TOKENS", "1024")),
        max_steps=int(env.get("LEDGERLINE_MAX_STEPS", "3")),
        temperature=float(env.get("LEDGERLINE_TEMPERATURE", "0")),
        think=_optional_bool(env.get("LEDGERLINE_THINK")),
        timeout_seconds=float(env.get("LEDGERLINE_TIMEOUT_SECONDS", "180")),
        review_confidence_threshold=float(env.get("LEDGERLINE_REVIEW_CONFIDENCE", "0.7")),
        prompt_file=_path(env.get("LEDGERLINE_PROMPT_FILE", "prompts/extract_v1.md")),
        log_file=_path(env.get("LEDGERLINE_LOG_FILE", "logs/latest.jsonl")),
    )
