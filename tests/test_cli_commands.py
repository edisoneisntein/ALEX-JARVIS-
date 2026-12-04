from __future__ import annotations

import io
import platform
import tempfile
import unittest
from contextlib import redirect_stdout

from alex_jarvis.cli import main


class CliCommandTests(unittest.TestCase):
    def test_tools_lists_closed_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temp, io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", temp, "tools"])
            printed = output.getvalue()
        self.assertEqual(code, 0)
        for tool_id in ("system.uname", "system.sw_vers", "git.status", "git.diff"):
            self.assertIn(tool_id, printed)

    def test_run_system_uname(self) -> None:
        with tempfile.TemporaryDirectory() as temp, io.StringIO() as output, redirect_stdout(output):
            code = main(["--workspace", temp, "run", "system.uname"])
            printed = output.getvalue()
        self.assertEqual(code, 0 if platform.system() == "Darwin" else 1)
        self.assertIn("system.uname", printed)


if __name__ == "__main__":
    unittest.main()
