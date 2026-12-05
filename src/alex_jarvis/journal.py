"""Journal JSONL durable. Es auditable por convención, no inmutable."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from .contracts import new_id, utc_now

SENSITIVE_KEYS = {
    "api_key",
    "authorization",
    "content",
    "password",
    "prompt",
    "secret",
    "text",
    "token",
}


def sanitize(value: Any) -> Any:
    """Evita copiar contenido o credenciales al journal."""
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if str(key).lower() in SENSITIVE_KEYS else sanitize(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [sanitize(item) for item in value]
    return value


class RunJournal:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, task_id: str | None, event: str, payload: dict[str, Any] | None = None) -> str:
        record = {
            "id": new_id("evt"),
            "timestamp": utc_now(),
            "task_id": task_id,
            "event": event,
            "payload": sanitize(payload or {}),
        }
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        return record["id"]

    def prune_before(self, cutoff: str, *, dry_run: bool = True) -> int:
        """Compacta el journal conservando registros recientes; requiere opt-in."""
        with self._lock:
            records = self.read()
            kept = [record for record in records if record["timestamp"] >= cutoff]
            pruned = len(records) - len(kept)
            if not dry_run and pruned:
                temporary = self.path.with_suffix(".retention.tmp")
                with temporary.open("w", encoding="utf-8") as handle:
                    for record in kept:
                        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
        if not dry_run and pruned:
            self.append(None, "retention.pruned", {"records": pruned})
        return pruned

    def read(self, task_id: str | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        records: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"Journal corrupto en línea {line_number}") from error
                if task_id is None or record.get("task_id") == task_id:
                    records.append(record)
        return records
