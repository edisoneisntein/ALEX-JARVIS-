from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout

from alex_jarvis.cli import main


class CliBackupTests(unittest.TestCase):
    def invoke(self, workspace: str, *args: str) -> tuple[int, dict]:
        with io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", workspace, *args])
            printed = output.getvalue()
        return code, json.loads(printed)

    def test_backup_restore_and_retention_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            self.invoke(temp, "remember", "recuerdo original")
            code, created = self.invoke(temp, "backup", "create")
            self.assertEqual(code, 0)
            self.assertTrue(created["valid"])
            backup_dir = created["backup_dir"]

            code, verified = self.invoke(temp, "backup", "verify", backup_dir)
            self.assertTrue(verified["valid"])

            self.invoke(temp, "remember", "recuerdo posterior")
            code, restored = self.invoke(temp, "backup", "restore", backup_dir, "--yes")
            self.assertEqual(code, 0, restored)
            self.assertEqual(restored["status"], "restored")

            code, recalled = self.invoke(temp, "recall", "posterior")
            self.assertEqual(recalled["records"], [])
            code, recalled = self.invoke(temp, "recall", "original")
            self.assertEqual(len(recalled["records"]), 1)

            code, preview = self.invoke(temp, "retention")
            self.assertEqual(code, 0)
            self.assertTrue(preview["dry_run"])
            code, error = self.invoke(temp, "retention", "--apply")
            self.assertEqual(code, 2)
            self.assertIn("--yes", error["error"])


if __name__ == "__main__":
    unittest.main()
