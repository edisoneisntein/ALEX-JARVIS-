from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout

from alex_jarvis.cli import main


class CliMemoryTests(unittest.TestCase):
    def invoke(self, workspace: str, *args: str) -> tuple[int, dict]:
        with io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", workspace, *args])
            printed = output.getvalue()
        return code, json.loads(printed)

    def test_remember_recall_correct_forget_offline(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            code, saved = self.invoke(temp, "remember", "El proyecto es ALEX", "--kind", "semantic")
            self.assertEqual(code, 0)
            record_id = saved["records"][0]["id"]

            code, recalled = self.invoke(temp, "recall", "proyecto ALEX")
            self.assertEqual(code, 0)
            self.assertEqual(recalled["records"][0]["content"], "El proyecto es ALEX")

            code, corrected = self.invoke(temp, "correct", record_id, "El proyecto es A.L.E.X.")
            self.assertEqual(code, 0)
            replacement_id = corrected["records"][0]["id"]

            code, forgotten = self.invoke(temp, "forget", replacement_id)
            self.assertEqual(code, 0)
            self.assertEqual(forgotten["status"], "deleted")

            code, recalled = self.invoke(temp, "recall", "ALEX")
            self.assertEqual(recalled["records"], [])
            self.assertNotIn("A.L.E.X.", self.invoke(temp, "memory-export")[1]["export_json"])


if __name__ == "__main__":
    unittest.main()
