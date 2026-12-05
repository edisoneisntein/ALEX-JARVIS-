"""Persistencia SQLite de tareas y controles del orquestador."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .contracts import Task, TaskState, utc_now

RECOVERABLE_STATES = (
    TaskState.APPROVED.value,
    TaskState.RUNNING.value,
    TaskState.VERIFYING.value,
)


class TaskStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                state TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        self._db.commit()

    def save(self, task: Task) -> None:
        task.updated_at = utc_now()
        payload = json.dumps(task.to_dict(), ensure_ascii=False)
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO tasks(id, state, payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    state=excluded.state,
                    payload=excluded.payload,
                    updated_at=excluded.updated_at
                """,
                (task.id, task.state.value, payload, task.created_at, task.updated_at),
            )

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            row = self._db.execute(
                "SELECT payload FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return Task.from_dict(json.loads(row[0])) if row else None

    def list(self) -> list[Task]:
        with self._lock:
            rows = self._db.execute(
                "SELECT payload FROM tasks ORDER BY created_at ASC"
            ).fetchall()
        return [Task.from_dict(json.loads(row[0])) for row in rows]

    def recover_interrupted(self) -> list[Task]:
        """Marca ejecuciones interrumpidas; nunca las repite automáticamente."""
        recovered: list[Task] = []
        for task in self.list():
            if task.state.value in RECOVERABLE_STATES:
                task.state = TaskState.FAILED
                task.error = "Ejecución interrumpida; requiere revisión antes de reintentar."
                self.save(task)
                recovered.append(task)
        return recovered

    def purge_terminal_before(self, cutoff: str, *, dry_run: bool = True) -> int:
        terminal = {
            TaskState.SUCCEEDED.value,
            TaskState.FAILED.value,
            TaskState.BLOCKED.value,
            TaskState.CANCELLED.value,
        }
        with self._lock:
            rows = self._db.execute(
                "SELECT id, state FROM tasks WHERE updated_at < ?", (cutoff,)
            ).fetchall()
            ids = [row[0] for row in rows if row[1] in terminal]
            if not dry_run and ids:
                self._db.executemany("DELETE FROM tasks WHERE id = ?", [(task_id,) for task_id in ids])
                self._db.commit()
        return len(ids)

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO meta(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, value),
            )

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def close(self) -> None:
        with self._lock:
            self._db.close()
