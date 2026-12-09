"""Writes one JSON line for every model call."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_lock = threading.Lock()


def write_call_record(log_file: Path, record: dict[str, Any]) -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **record}
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with _lock, log_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
