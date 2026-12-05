from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alex_jarvis.contracts import Action, ActionKind, Task, TaskState
from alex_jarvis.journal import RunJournal
from alex_jarvis.memory import MemoryKind, MemoryStatus, MemoryStore
from alex_jarvis.retention import RetentionPolicy, RetentionService
from alex_jarvis.task_store import TaskStore


class RetentionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "data"
        self.memory = MemoryStore(self.data / "memory.sqlite")
        self.tasks = TaskStore(self.data / "tasks.sqlite")
        self.journal = RunJournal(self.data / "journal.jsonl")
        self.old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()

        self.records = {}
        for kind in (MemoryKind.EPISODIC, MemoryKind.OPERATIONAL, MemoryKind.SEMANTIC, MemoryKind.PROJECT):
            self.records[kind] = self.memory.save(kind, f"contenido {kind.value}", provenance="test")
        self.deleted = self.memory.save(MemoryKind.EPISODIC, "tombstone antiguo", provenance="test")
        self.memory.delete(self.deleted["id"])
        for record in [*self.records.values(), self.deleted]:
            self.memory._connection.execute(
                "UPDATE memories SET created_at = ?, updated_at = ? WHERE id = ?",
                (self.old, self.old, record["id"]),
            )
        self.memory._connection.commit()

        action = Action(ActionKind.CREATE_FILE, "test", {"path": "x", "content": "x"})
        self.terminal = Task(action, state=TaskState.SUCCEEDED)
        self.pending = Task(action, state=TaskState.AWAITING_APPROVAL)
        self.tasks.save(self.terminal)
        self.tasks.save(self.pending)
        self.tasks._db.execute("UPDATE tasks SET updated_at = ?", (self.old,))
        self.tasks._db.commit()

        self.journal.append(None, "old.event")
        self.journal.append(None, "recent.event")
        lines = self.journal.path.read_text().splitlines()
        old_record = json.loads(lines[0])
        old_record["timestamp"] = self.old
        lines[0] = json.dumps(old_record)
        self.journal.path.write_text("\n".join(lines) + "\n")

        checkpoints = self.data / "checkpoints"
        checkpoints.mkdir(parents=True, exist_ok=True)
        self.checkpoint = checkpoints / "old.bak"
        self.checkpoint.write_text("old")
        timestamp = (datetime.now(timezone.utc) - timedelta(days=200)).timestamp()
        os.utime(self.checkpoint, (timestamp, timestamp))

        self.service = RetentionService(self.memory, self.tasks, self.journal, self.data)
        self.policy = RetentionPolicy(enabled=True)

    def tearDown(self) -> None:
        self.memory.close()
        self.tasks.close()
        self.temp.cleanup()

    def test_preview_counts_without_modifying_anything(self) -> None:
        report = self.service.apply(self.policy, dry_run=True)
        self.assertEqual(report.memory_deleted, 2)
        self.assertEqual(report.tombstones_purged, 1)
        self.assertEqual(report.tasks_purged, 1)
        self.assertEqual(report.journal_records_pruned, 1)
        self.assertEqual(report.checkpoints_deleted, 1)
        self.assertEqual(len(self.memory.list(status=None)), 5)
        self.assertIsNotNone(self.tasks.get(self.terminal.id))
        self.assertTrue(self.checkpoint.exists())

    def test_apply_purges_only_authorized_old_data(self) -> None:
        report = self.service.apply(self.policy, dry_run=False)
        self.assertFalse(report.dry_run)
        for kind in (MemoryKind.EPISODIC, MemoryKind.OPERATIONAL):
            self.assertEqual(self.memory.get(self.records[kind]["id"])["status"], MemoryStatus.DELETED.value)
        for kind in (MemoryKind.SEMANTIC, MemoryKind.PROJECT):
            self.assertEqual(self.memory.get(self.records[kind]["id"])["status"], MemoryStatus.ACTIVE.value)
        self.assertIsNone(self.memory.get(self.deleted["id"]))
        self.assertIsNone(self.tasks.get(self.terminal.id))
        self.assertIsNotNone(self.tasks.get(self.pending.id))
        events = self.journal.read()
        self.assertTrue(any(event["event"] == "recent.event" for event in events))
        self.assertTrue(any(event["event"] == "retention.pruned" for event in events))
        self.assertFalse(any(event["event"] == "old.event" for event in events))
        self.assertFalse(self.checkpoint.exists())

    def test_disabled_policy_does_nothing(self) -> None:
        report = self.service.apply(RetentionPolicy(enabled=False), dry_run=False)
        self.assertFalse(report.enabled)
        self.assertEqual(report.memory_deleted, 0)
        self.assertEqual(len(self.memory.list(status=None)), 5)


if __name__ == "__main__":
    unittest.main()
