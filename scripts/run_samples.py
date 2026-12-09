"""Send the five sample emails through POST /ask and save one JSON file each.

    uv run python scripts/run_samples.py

With no arguments, the script starts the Ledgerline service on a free local
port, clears logs/latest.jsonl, sends each email over real HTTP, validates
each returned object against the Invoice schema, and writes runs/<name>.json.

To use a service that is already running:

    uv run python scripts/run_samples.py --base-url http://127.0.0.1:8000

This script needs a running Ollama and OLLAMA_MODEL set in .env.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ledgerline.config import load_settings  # noqa: E402
from ledgerline.schema import Invoice  # noqa: E402

EMAIL_DIR = ROOT / "samples" / "emails"
RUNS_DIR = ROOT / "runs"


def start_local_service() -> tuple[str, uvicorn.Server]:
    from ledgerline.app import app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base_url}/health", timeout=1).status_code == 200:
                return base_url, server
        except httpx.HTTPError:
            time.sleep(0.1)
    raise SystemExit("The local service did not start.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", help="Use a running service instead of starting one")
    args = parser.parse_args()

    settings = load_settings()
    server = None
    base_url = args.base_url
    if not base_url:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        settings.log_file.write_text("")  # logs/latest.jsonl holds this run only
        base_url, server = start_local_service()

    RUNS_DIR.mkdir(exist_ok=True)
    emails = sorted(EMAIL_DIR.glob("*.txt"))
    print(f"Service: {base_url}   Model: {settings.ollama_model}   Emails: {len(emails)}\n")

    failed = 0
    for path in emails:
        response = httpx.post(
            f"{base_url}/ask",
            json={"email": path.read_text(encoding="utf-8"), "email_id": path.stem},
            timeout=settings.timeout_seconds * 3 + 30,
        )
        output = RUNS_DIR / f"{path.stem}.json"
        if response.status_code == 200:
            invoice = Invoice.model_validate_json(response.text)  # validate what came back
            output.write_text(invoice.model_dump_json(indent=2) + "\n", encoding="utf-8")
            calls = response.headers.get("X-Ledgerline-Model-Calls")
            print(f"OK    {path.stem}: calls={calls} review={invoice.needs_human_review} "
                  f"confidence={invoice.confidence}")
            if invoice.review_reason:
                print(f"      reason: {invoice.review_reason}")
        else:
            failed += 1
            output.write_text(json.dumps(
                {"http_status": response.status_code, "response": response.json()}, indent=2) + "\n")
            print(f"FAIL  {path.stem}: HTTP {response.status_code} {response.text[:300]}")

    if server:
        server.should_exit = True
    print(f"\nOutputs: {RUNS_DIR}/   Call log: {settings.log_file}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
