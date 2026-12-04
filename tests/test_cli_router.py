from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout

from alex_jarvis.cli import main


class CliRouterTests(unittest.TestCase):
    def invoke(self, workspace: str, *args: str) -> tuple[int, dict]:
        with io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", workspace, *args])
            printed = output.getvalue()
        return code, json.loads(printed)

    def test_offline_ai_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            code, payload = self.invoke(temp, "ai-status")
        self.assertEqual(code, 0)
        self.assertFalse(payload["active"])
        self.assertEqual(payload["status"], "offline")

    def test_offline_propose_never_executes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            code, payload = self.invoke(temp, "propose", "crea un archivo")
        self.assertEqual(code, 1)
        self.assertFalse(payload["active"])
        self.assertFalse(payload["executed"])
        self.assertIsNone(payload["proposal"])

    def test_model_and_remote_consent_are_required(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            code, payload = self.invoke(temp, "ai-status", "--provider", "ollama")
            self.assertEqual(code, 2)
            self.assertIn("--model", payload["error"])

            code, payload = self.invoke(
                temp,
                "propose",
                "hola",
                "--provider",
                "remote",
                "--model",
                "remote-model",
                "--remote-url",
                "https://example.com",
                "--api-key-env",
                "ALEX_TEST_KEY",
            )
            self.assertEqual(code, 2)
            self.assertIn("consentimiento", payload["error"])


if __name__ == "__main__":
    unittest.main()
