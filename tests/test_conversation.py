from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alex_jarvis.contracts import DataClassification, TaskState
from alex_jarvis.conversation import ConversationService, ConversationStatus
from alex_jarvis.orchestrator import Orchestrator
from alex_jarvis.roles import AuditReport
from alex_jarvis.router import ModelRouter, ProviderResult


class StubProvider:
    provider_id = "stub"
    destination = "local-test"
    model = "stub-model"

    def __init__(self, text: str) -> None:
        self.text = text

    def is_available(self) -> bool:
        return True

    def generate(self, request) -> ProviderResult:
        return ProviderResult(self.text)


class ConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.alex = Orchestrator(self.root, Path(self.temp.name) / "data")

    def tearDown(self) -> None:
        self.alex.close()
        self.temp.cleanup()

    def router_for(self, action: dict) -> ModelRouter:
        return ModelRouter(StubProvider(json.dumps(action)))

    def test_offline_does_not_create_task(self) -> None:
        result = ConversationService(ModelRouter.offline(), self.alex).act("crea algo")
        self.assertEqual(result.status, ConversationStatus.INACTIVE)
        self.assertIsNone(result.task)
        self.assertEqual(self.alex.store.list(), [])

    def test_create_completes_and_audits_real_file(self) -> None:
        router = self.router_for({
            "kind": "file.create",
            "description": "Crear nota",
            "parameters": {"path": "nota.txt", "content": "hola"},
        })
        result = ConversationService(router, self.alex).act("crea una nota")
        self.assertEqual(result.status, ConversationStatus.COMPLETED, result.message)
        self.assertEqual((self.root / "nota.txt").read_text(), "hola")
        self.assertTrue(result.audit.accepted)
        self.assertTrue(result.to_public_dict()["verified"])
        journal = (Path(self.temp.name) / "data" / "journal.jsonl").read_text()
        self.assertIn("audit.accepted", journal)

    def test_overwrite_requires_human_decision_then_audits(self) -> None:
        path = self.root / "nota.txt"
        self.root.mkdir(parents=True, exist_ok=True)
        path.write_text("original")
        router = self.router_for({
            "kind": "file.overwrite",
            "parameters": {"path": "nota.txt", "content": "nuevo"},
        })
        service = ConversationService(router, self.alex)
        pending = service.act("modifica la nota")
        self.assertEqual(pending.status, ConversationStatus.AWAITING_APPROVAL)
        self.assertEqual(path.read_text(), "original")

        completed = service.decide(pending.task.id, "once")
        self.assertEqual(completed.status, ConversationStatus.COMPLETED)
        self.assertEqual(path.read_text(), "nuevo")

        second = service.act("modifica otra vez")
        self.assertEqual(second.status, ConversationStatus.AWAITING_APPROVAL)
        self.assertEqual(path.read_text(), "nuevo")

    def test_rejection_leaves_file_untouched(self) -> None:
        path = self.root / "nota.txt"
        self.root.mkdir(parents=True, exist_ok=True)
        path.write_text("original")
        router = self.router_for({
            "kind": "file.overwrite",
            "parameters": {"path": "nota.txt", "content": "cambiado"},
        })
        service = ConversationService(router, self.alex)
        pending = service.act("modifica")
        rejected = service.decide(pending.task.id, "reject")
        self.assertEqual(rejected.status, ConversationStatus.BLOCKED)
        self.assertEqual(path.read_text(), "original")

    def test_audit_rejection_becomes_failure_not_success(self) -> None:
        path = self.root / "nota.txt"
        self.root.mkdir(parents=True, exist_ok=True)
        path.write_text("original")
        router = self.router_for({
            "kind": "file.overwrite",
            "parameters": {"path": "nota.txt", "content": "nuevo"},
        })
        service = ConversationService(router, self.alex)
        pending = service.act("modifica")
        with patch.object(service, "audit_task", return_value=AuditReport(False, "evidencia contradictoria")):
            result = service.decide(pending.task.id, "once")
        self.assertEqual(result.status, ConversationStatus.AUDIT_REJECTED)
        self.assertEqual(result.task.state, TaskState.FAILED)

    def test_tampering_is_detected_by_independent_audit(self) -> None:
        router = self.router_for({
            "kind": "file.create",
            "parameters": {"path": "evidencia.txt", "content": "original"},
        })
        service = ConversationService(router, self.alex)
        completed = service.act("crea evidencia")
        (self.root / "evidencia.txt").write_text("manipulado")
        report = service.audit_task(completed.task)
        self.assertFalse(report.accepted)

    def test_model_path_traversal_fails_without_outside_file(self) -> None:
        router = self.router_for({
            "kind": "file.create",
            "parameters": {"path": "../escape.txt", "content": "x"},
        })
        result = ConversationService(router, self.alex).act("escribe fuera")
        self.assertEqual(result.status, ConversationStatus.FAILED)
        self.assertFalse((Path(self.temp.name) / "escape.txt").exists())

    def test_invalid_model_output_creates_nothing(self) -> None:
        service = ConversationService(ModelRouter(StubProvider("No puedo ayudarte")), self.alex)
        result = service.act("haz algo")
        self.assertEqual(result.status, ConversationStatus.INACTIVE)
        self.assertEqual(self.alex.store.list(), [])


if __name__ == "__main__":
    unittest.main()
