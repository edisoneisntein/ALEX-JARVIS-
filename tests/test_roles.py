from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from alex_jarvis.contracts import Action, ActionKind, DataClassification, Task, TaskState, ToolResult
from alex_jarvis.orchestrator import Orchestrator
from alex_jarvis.roles import AuditorRole, CoordinatorRole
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
        return ProviderResult(self.text, {"total_ms": 1})


class CoordinatorTests(unittest.TestCase):
    def test_valid_json_becomes_proposal_without_execution(self) -> None:
        payload = {
            "kind": "file.create",
            "description": "Crear nota",
            "parameters": {"path": "nota.txt", "content": "hola"},
            "destination": None,
        }
        coordinator = CoordinatorRole(ModelRouter(StubProvider(json.dumps(payload))))
        result = coordinator.propose("crea una nota", data_classification=DataClassification.PERSONAL)
        self.assertTrue(result.active, result.error)
        self.assertEqual(result.action.kind, ActionKind.CREATE_FILE)
        self.assertEqual(result.action.data_classification, DataClassification.PERSONAL)
        self.assertFalse(Path("nota.txt").exists())

    def test_markdown_json_is_supported_but_free_text_is_rejected(self) -> None:
        payload = {"kind": "file.read", "parameters": {"path": "a.txt"}}
        coordinator = CoordinatorRole(ModelRouter(StubProvider("```json\n" + json.dumps(payload) + "\n```")))
        self.assertTrue(coordinator.propose("lee").active)

        invalid = CoordinatorRole(ModelRouter(StubProvider("Voy a crear el archivo por ti")))
        result = invalid.propose("crea")
        self.assertFalse(result.active)
        self.assertIsNone(result.action)

    def test_extra_fields_and_unknown_actions_are_rejected(self) -> None:
        extra = {"kind": "file.read", "parameters": {}, "approved": True}
        result = CoordinatorRole(ModelRouter(StubProvider(json.dumps(extra)))).propose("lee")
        self.assertFalse(result.active)
        self.assertIn("Claves no permitidas", result.error)

        unknown = {"kind": "system.format", "parameters": {}}
        result = CoordinatorRole(ModelRouter(StubProvider(json.dumps(unknown)))).propose("formatea")
        self.assertFalse(result.active)

    def test_semantically_invalid_action_is_rejected_before_execution(self) -> None:
        malformed = {"kind": "file.create", "parameters": {"dest": "nota.txt"}}
        result = CoordinatorRole(ModelRouter(StubProvider(json.dumps(malformed)))).propose("crea")
        self.assertFalse(result.active)
        self.assertIsNone(result.action)
        self.assertIn("parameters.path", result.error)

    def test_offline_returns_no_action(self) -> None:
        result = CoordinatorRole(ModelRouter.offline()).propose("haz algo")
        self.assertFalse(result.active)
        self.assertIsNone(result.action)


class AuditorTests(unittest.TestCase):
    def test_auditor_requires_success_and_independent_evidence(self) -> None:
        task = Task(
            action=Action(ActionKind.CREATE_FILE, "prueba", {"path": "x", "content": "x"}),
            state=TaskState.SUCCEEDED,
        )
        auditor = AuditorRole()
        missing = auditor.review(task, lambda action: ToolResult(success=True, evidence={}))
        self.assertFalse(missing.accepted)

        rejected = auditor.review(task, lambda action: ToolResult(success=False, error="contradicción"))
        self.assertFalse(rejected.accepted)

        accepted = auditor.review(
            task,
            lambda action: ToolResult(success=True, evidence={"verified_against_disk": True}),
        )
        self.assertTrue(accepted.accepted)

        task.state = TaskState.FAILED
        self.assertFalse(auditor.review(task, lambda action: ToolResult(success=True, evidence={"x": 1})).accepted)

    def test_auditor_rereads_disk_and_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "workspace"
            alex = Orchestrator(root, Path(temp) / "data")
            try:
                task = alex.submit(
                    Action(
                        ActionKind.CREATE_FILE,
                        "crear evidencia",
                        {"path": "evidencia.txt", "content": "original"},
                    )
                )
                auditor = AuditorRole()
                accepted = auditor.review(task, alex.files.verify)
                self.assertTrue(accepted.accepted, accepted.reason)

                (root / "evidencia.txt").write_text("manipulado")
                rejected = auditor.review(task, alex.files.verify)
                self.assertFalse(rejected.accepted)
            finally:
                alex.close()


if __name__ == "__main__":
    unittest.main()
