from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from alex_jarvis.contracts import DataClassification
from alex_jarvis.memory import MemoryKind, MemoryStatus, MemoryStore
from alex_jarvis.memory_service import MemoryService


class MemoryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "memory.sqlite"
        self.store = MemoryStore(self.path)
        self.service = MemoryService(self.store)

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_remember_recall_correct_forget_and_persistence(self) -> None:
        saved = self.service.remember("El proyecto se llama ALEX", kind=MemoryKind.SEMANTIC)
        record = saved.records[0]
        self.assertEqual(record["provenance"]["source"], "user")

        recalled = self.service.recall("nombre del proyecto ALEX")
        self.assertEqual(recalled.status, "found")
        self.assertEqual(recalled.records[0]["content"], "El proyecto se llama ALEX")

        corrected = self.service.correct(record["id"], "El proyecto se llama A.L.E.X.")
        self.assertEqual(self.store.get(record["id"])["status"], MemoryStatus.CORRECTED.value)
        self.assertEqual(corrected.records[0]["provenance"]["source"], "user-correction")

        self.service.forget(corrected.records[0]["id"])
        self.assertEqual(self.service.recall("ALEX").records, [])
        self.assertNotIn("A.L.E.X.", self.service.export().export_json)

        self.store.close()
        self.store = MemoryStore(self.path)
        self.service = MemoryService(self.store)
        self.assertEqual(self.service.list().records, [])

    def test_secret_is_rejected_at_service_boundary(self) -> None:
        with self.assertRaises(ValueError):
            self.service.remember("password=real", sensitivity=DataClassification.SECRET)

    def test_tombstone_does_not_retain_content(self) -> None:
        record = self.service.remember("contenido temporal").records[0]
        self.service.forget(record["id"])
        tombstone = self.store.get(record["id"])
        self.assertEqual(tombstone["status"], MemoryStatus.DELETED.value)
        self.assertIsNone(tombstone["content"])
        self.assertIsNone(tombstone["provenance"])


if __name__ == "__main__":
    unittest.main()
