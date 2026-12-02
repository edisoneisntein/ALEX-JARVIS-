from __future__ import annotations

import json
import math
import sqlite3
import tempfile
import unittest
from pathlib import Path

from alex_jarvis.contracts import DataClassification
from alex_jarvis.memory import MemoryKind, MemoryStatus, MemoryStore


class MemoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "memory.sqlite3"
        self.store = MemoryStore(self.database_path)

    def tearDown(self) -> None:
        self.store.close()
        self.temporary_directory.cleanup()

    def save_memory(self, content: str = "Recuerdo de prueba", **overrides):
        values = {
            "kind": MemoryKind.PROFILE,
            "provenance": {"source": "unittest", "actor": "user"},
            "confidence": 0.75,
            "sensitivity": DataClassification.PERSONAL,
            "read_permissions": ["owner", "alex"],
            "evidence_uri": "file:///tmp/evidence.txt",
        }
        values.update(overrides)
        return self.store.save(content=content, **values)

    def test_supports_all_five_memory_kinds(self) -> None:
        expected_contents = {}
        for kind in MemoryKind:
            content = f"Contenido {kind.value}"
            record = self.save_memory(content=content, kind=kind)
            expected_contents[kind.value] = content
            self.assertEqual(record["kind"], kind.value)
            self.assertEqual(record["status"], MemoryStatus.ACTIVE.value)

        self.assertEqual(len(self.store.list()), 5)
        for kind in MemoryKind:
            records = self.store.list(kind)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["content"], expected_contents[kind.value])

    def test_persists_after_close_and_reopen(self) -> None:
        saved = self.save_memory("Preferencia persistente: usar métricas")
        self.store.close()

        self.store = MemoryStore(self.database_path)
        restored = self.store.get(saved["id"])
        self.assertIsNotNone(restored)
        self.assertEqual(restored, saved)
        self.assertEqual(
            self.store.search("métricas")[0]["id"], saved["id"]
        )
        journal_mode = self.store._connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]
        foreign_keys = self.store._connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]
        self.assertEqual(journal_mode.lower(), "wal")
        self.assertEqual(foreign_keys, 1)

    def test_search_uses_fts_and_filters_kind_and_status(self) -> None:
        profile = self.save_memory("El usuario prefiere café sin azúcar")
        project = self.save_memory(
            "El proyecto utiliza SQLite FTS5", kind=MemoryKind.PROJECT
        )
        corrected = self.store.correct(
            project["id"], "El proyecto utiliza SQLite FTS5 y WAL"
        )

        self.assertEqual(
            [item["id"] for item in self.store.search("café")], [profile["id"]]
        )
        self.assertEqual(
            [item["id"] for item in self.store.search("SQLite")],
            [corrected["id"]],
        )
        self.assertEqual(
            [item["id"] for item in self.store.search("SQLite", kind="project")],
            [corrected["id"]],
        )
        historical = self.store.search("SQLite", include_corrected=True)
        self.assertEqual(
            {item["id"] for item in historical},
            {project["id"], corrected["id"]},
        )
        self.assertEqual(self.store.search("café", kind="episodic"), [])

    def test_provenance_and_metadata_round_trip(self) -> None:
        provenance = {
            "source": "conversation",
            "message_id": "msg-42",
            "corroboration": ["explicit-user-statement"],
        }
        saved = self.save_memory(
            "La reunión es el lunes",
            kind=MemoryKind.EPISODIC,
            provenance=provenance,
            sensitivity=DataClassification.CONFIDENTIAL,
            read_permissions=("owner",),
            confidence=1,
        )

        restored = self.store.get(saved["id"])
        self.assertEqual(restored["provenance"], provenance)
        self.assertEqual(restored["sensitivity"], "confidential")
        self.assertEqual(restored["read_permissions"], ["owner"])
        self.assertEqual(restored["confidence"], 1.0)
        self.assertEqual(restored["evidence_uri"], "file:///tmp/evidence.txt")
        self.assertIsNone(restored["replaced_by"])
        self.assertIsNone(restored["replaces"])
        self.assertEqual(restored["created_at"], restored["updated_at"])

    def test_correction_preserves_history_and_bidirectional_reference(self) -> None:
        original = self.save_memory("La reunión es el lunes", confidence=0.6)
        replacement = self.store.correct(
            original["id"],
            "La reunión es el martes",
            provenance={"source": "explicit-correction"},
            confidence=0.9,
        )

        old = self.store.get(original["id"])
        self.assertEqual(old["content"], "La reunión es el lunes")
        self.assertEqual(old["status"], MemoryStatus.CORRECTED.value)
        self.assertEqual(old["replaced_by"], replacement["id"])
        self.assertGreaterEqual(old["updated_at"], original["updated_at"])
        self.assertEqual(replacement["replaces"], original["id"])
        self.assertEqual(replacement["status"], MemoryStatus.ACTIVE.value)
        self.assertEqual(replacement["confidence"], 0.9)
        self.assertEqual(
            [item["id"] for item in self.store.list()], [replacement["id"]]
        )
        history = self.store.list(status=None)
        self.assertEqual({item["id"] for item in history}, {old["id"], replacement["id"]})
        with self.assertRaises(ValueError):
            self.store.correct(original["id"], "Otra corrección")

    def test_correction_and_repetition_do_not_manufacture_confidence(self) -> None:
        first = self.save_memory("Dato repetido", confidence=0.4)
        second = self.save_memory("Dato repetido", confidence=0.4)
        replacement = self.store.correct(first["id"], "Dato corregido")

        self.assertEqual(first["confidence"], 0.4)
        self.assertEqual(second["confidence"], 0.4)
        self.assertEqual(replacement["confidence"], first["confidence"])

    def test_delete_leaves_tombstone_without_search_or_export_leak(self) -> None:
        secret = "frase-privada-que-no-debe-sobrevivir"
        saved = self.save_memory(secret, provenance={"source": secret})

        self.assertTrue(self.store.delete(saved["id"]))
        self.assertFalse(self.store.delete(saved["id"]))
        self.assertFalse(self.store.delete("mem_inexistente"))
        tombstone = self.store.get(saved["id"])
        self.assertEqual(tombstone["status"], MemoryStatus.DELETED.value)
        self.assertIsNone(tombstone["content"])
        self.assertIsNone(tombstone["provenance"])
        self.assertIsNone(tombstone["evidence_uri"])
        self.assertEqual(self.store.search("frase-privada"), [])
        self.assertEqual(
            self.store.search("frase-privada", include_corrected=True), []
        )
        self.assertNotIn(saved["id"], [item["id"] for item in self.store.list()])

        exported = self.store.export()
        self.assertNotIn(secret, exported)
        exported_records = {
            item["id"]: item for item in json.loads(exported)
        }
        self.assertIsNone(exported_records[saved["id"]]["content"])

        with sqlite3.connect(self.database_path) as connection:
            stored_content = connection.execute(
                "SELECT content FROM memories WHERE id = ?", (saved["id"],)
            ).fetchone()[0]
            index_rows = connection.execute(
                "SELECT count(*) FROM memories_fts WHERE record_id = ?",
                (saved["id"],),
            ).fetchone()[0]
        self.assertIsNone(stored_content)
        self.assertEqual(index_rows, 0)

    def test_export_is_json_and_can_be_written_to_a_file(self) -> None:
        active = self.save_memory("Dato exportable áéíóú")
        export_path = Path(self.temporary_directory.name) / "exports" / "memory.json"

        payload = self.store.export(export_path)
        records = json.loads(payload)
        self.assertEqual(export_path.read_text(encoding="utf-8"), payload)
        self.assertEqual(records[0]["id"], active["id"])
        self.assertEqual(records[0]["content"], "Dato exportable áéíóú")

    def test_validates_save_fields(self) -> None:
        invalid_calls = {
            "kind": lambda: self.save_memory(kind="unknown"),
            "empty content": lambda: self.save_memory("  "),
            "non-string content": lambda: self.save_memory(42),
            "negative confidence": lambda: self.save_memory(confidence=-0.01),
            "high confidence": lambda: self.save_memory(confidence=1.01),
            "boolean confidence": lambda: self.save_memory(confidence=True),
            "nan confidence": lambda: self.save_memory(confidence=math.nan),
            "infinite confidence": lambda: self.save_memory(confidence=math.inf),
            "confidence type": lambda: self.save_memory(confidence="0.5"),
            "sensitivity": lambda: self.save_memory(sensitivity="restricted"),
            "permissions type": lambda: self.save_memory(read_permissions="owner"),
            "permission value": lambda: self.save_memory(read_permissions=["owner", 2]),
            "provenance type": lambda: self.save_memory(provenance=["user"]),
            "provenance json": lambda: self.save_memory(
                provenance={"confidence": math.nan}
            ),
            "evidence": lambda: self.save_memory(evidence_uri=""),
        }
        for name, call in invalid_calls.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                call()
        self.assertEqual(self.store.list(), [])

    def test_validates_queries_limits_and_ids(self) -> None:
        saved = self.save_memory()
        for query in ("", "   ", None):
            with self.subTest(query=query), self.assertRaises(ValueError):
                self.store.search(query)
        for limit in (0, -1, True, 1.5):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.store.search("Recuerdo", limit=limit)
        with self.assertRaises(ValueError):
            self.store.list(limit=0)
        with self.assertRaises(ValueError):
            self.store.get("")
        self.assertIsNone(self.store.get("mem_inexistente"))
        with self.assertRaises(KeyError):
            self.store.correct("mem_inexistente", "Nuevo contenido")
        with self.assertRaises(ValueError):
            self.store.correct(saved["id"], "", confidence=0.5)

    def test_close_is_idempotent_and_closed_store_rejects_operations(self) -> None:
        self.store.close()
        self.store.close()
        with self.assertRaises(RuntimeError):
            self.store.list()
        with self.assertRaises(RuntimeError):
            self.store.save("profile", "No se debe guardar")


if __name__ == "__main__":
    unittest.main()
