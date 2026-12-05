from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from alex_jarvis.backup_service import BackupService
from alex_jarvis.contracts import Action, ActionKind
from alex_jarvis.memory import MemoryStore
from alex_jarvis.orchestrator import Orchestrator


class BackupServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.data = Path(self.temp.name) / "data"
        self.alex = Orchestrator(self.root, self.data)
        self.task = self.alex.submit(
            Action(ActionKind.CREATE_FILE, "estado original", {"path": "original.txt", "content": "original"})
        )
        self.memory = self.alex.memory.save("project", "recuerdo original", provenance="test")

    def tearDown(self) -> None:
        self.alex.close()
        self.temp.cleanup()

    def test_live_backup_verify_and_reversible_restore(self) -> None:
        backup = BackupService(self.data).create_backup()
        verification = BackupService.verify_backup(backup)
        self.assertTrue(verification.valid, verification.errors)

        self.alex.close()
        self.alex = Orchestrator(self.root, self.data)
        new_memory = self.alex.memory.save("project", "recuerdo posterior", provenance="test")
        self.alex.close()

        with self.assertRaises(ValueError):
            BackupService(self.data).restore_backup(backup, overwrite=False)

        report = BackupService(self.data).restore_backup(backup, overwrite=True)
        self.assertIsNotNone(report.previous_data)
        self.assertTrue(Path(report.previous_data).exists())

        self.alex = Orchestrator(self.root, self.data)
        self.assertIsNotNone(self.alex.memory.get(self.memory["id"]))
        self.assertIsNone(self.alex.memory.get(new_memory["id"]))
        self.assertEqual(self.alex.store.get(self.task.id).state, self.task.state)

        previous_memory = MemoryStore(Path(report.previous_data) / "memory.sqlite")
        self.assertIsNotNone(previous_memory.get(new_memory["id"]))
        previous_memory.close()

    def test_tampered_backup_fails_verification_and_restore(self) -> None:
        backup = BackupService(self.data).create_backup()
        with (backup / "journal.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("corrupción\n")
        verification = BackupService.verify_backup(backup)
        self.assertFalse(verification.valid)
        with self.assertRaises(ValueError):
            BackupService(self.data).restore_backup(backup, overwrite=True)

    def test_missing_required_file_is_invalid(self) -> None:
        backup = BackupService(self.data).create_backup()
        (backup / "memory.sqlite").unlink()
        self.assertFalse(BackupService.verify_backup(backup).valid)


if __name__ == "__main__":
    unittest.main()
