from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from alex_jarvis.cli import main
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


class CliConversationTests(unittest.TestCase):
    def invoke(self, workspace: str, *args: str) -> tuple[int, dict]:
        with io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", workspace, *args])
            printed = output.getvalue()
        return code, json.loads(printed)

    def test_act_completes_create_flow(self) -> None:
        action = {"kind": "file.create", "parameters": {"path": "demo.txt", "content": "hola"}}
        router = ModelRouter(StubProvider(json.dumps(action)))
        with tempfile.TemporaryDirectory() as temp, patch("alex_jarvis.cli.router_from_args", return_value=router):
            code, payload = self.invoke(temp, "act", "crea demo")
            self.assertEqual(code, 0)
            self.assertEqual(payload["status"], "completed")
            self.assertTrue(payload["verified"])
            self.assertEqual(Path(temp, "demo.txt").read_text(), "hola")

    def test_offline_act_does_not_execute(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            code, payload = self.invoke(temp, "act", "crea un archivo")
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "inactive")
        self.assertFalse(payload["task_created"])


if __name__ == "__main__":
    unittest.main()
