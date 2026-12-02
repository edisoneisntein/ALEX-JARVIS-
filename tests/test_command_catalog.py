from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from alex_jarvis.tools.commands.catalog import CommandCatalog, default_catalog
from alex_jarvis.tools.commands.contracts import (
    CommandDefinition,
    CommandRequest,
    CommandResult,
    redact_text,
)


class CatalogTests(unittest.TestCase):
    def test_default_catalog_is_closed(self) -> None:
        catalog = default_catalog()
        self.assertEqual(
            [item.tool_id for item in catalog.list()],
            ["git.diff", "git.status", "system.sw_vers", "system.uname"],
        )
        with self.assertRaises(ValueError):
            catalog.get("shell.arbitrary")

    def test_fixed_commands_reject_extra_arguments(self) -> None:
        definition = default_catalog().get("system.uname")
        self.assertEqual(definition.arguments(), ("-a",))
        with self.assertRaises(ValueError):
            definition.arguments(("; touch hacked",))

    def test_paths_are_limited_and_injection_is_one_literal_argument(self) -> None:
        definition = default_catalog().get("git.diff")
        literal = "archivo; touch hacked.txt"
        self.assertEqual(definition.arguments((literal,)), ("diff", "--", literal))
        for invalid in ("/etc/passwd", "../secret", "-flag", "a/../../b"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                definition.arguments((invalid,))
        with self.assertRaises(ValueError):
            definition.arguments(tuple(f"file-{index}" for index in range(11)))

    def test_binding_hash_covers_arguments_cwd_and_configuration(self) -> None:
        definition = default_catalog().get("git.diff")
        base = definition.binding_hash(".", ("README.md",))
        self.assertNotEqual(base, definition.binding_hash(".", ("AGENTS.md",)))
        self.assertNotEqual(base, definition.binding_hash("subdir", ("README.md",)))
        self.assertNotEqual(base, replace(definition, timeout_seconds=6).binding_hash(".", ("README.md",)))

    def test_definition_validation(self) -> None:
        with self.assertRaises(ValueError):
            CommandDefinition("bad id", "/bin/echo")
        with self.assertRaises(ValueError):
            CommandDefinition("relative.binary", "bin/echo")
        with self.assertRaises(ValueError):
            CommandDefinition("network.command", "/bin/echo", network_allowed=True)
        with self.assertRaises(ValueError):
            CommandDefinition("timeout.command", "/bin/echo", timeout_seconds=0)
        with self.assertRaises(ValueError):
            CommandDefinition("paths.command", "/bin/echo", max_path_args=1)

    def test_executable_resolution_rejects_missing_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            missing = CommandDefinition("missing.command", str(Path(temp) / "missing"))
            with self.assertRaises(ValueError):
                missing.resolve_executable()
            link = Path(temp) / "echo-link"
            link.symlink_to("/bin/echo")
            linked = CommandDefinition("linked.command", str(link))
            with self.assertRaises(ValueError):
                linked.resolve_executable()

    def test_request_cwd_cannot_escape(self) -> None:
        with self.assertRaises(ValueError):
            CommandRequest("git.diff", cwd="../outside")
        with self.assertRaises(ValueError):
            CommandRequest("git.diff", cwd="/etc")

    def test_redaction(self) -> None:
        value = "token=abc password: xyz Bearer abc.def api_key=123"
        redacted = redact_text(value)
        for secret in ("abc", "xyz", "abc.def", "123"):
            self.assertNotIn(secret, redacted)
        result = CommandResult("tool", True, stdout=value)
        self.assertNotIn("abc", result.to_output()["stdout"])


if __name__ == "__main__":
    unittest.main()
