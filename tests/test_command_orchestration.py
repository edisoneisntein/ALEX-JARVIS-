from __future__ import annotations

import platform
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from alex_jarvis.contracts import Action, ActionKind, TaskState
from alex_jarvis.orchestrator import Orchestrator
from alex_jarvis.tools.commands.catalog import CommandCatalog
from alex_jarvis.tools.commands.contracts import CommandDefinition
from alex_jarvis.tools.commands.runner import CommandRunner
from alex_jarvis.tools.commands.sandbox import NoSandbox


class CommandOrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.alex = Orchestrator(self.root, Path(self.temp.name) / "data")

    def tearDown(self) -> None:
        self.alex.close()
        self.temp.cleanup()

    def test_command_end_to_end_and_journal_excludes_output(self) -> None:
        action = Action(
            ActionKind.RUN_COMMAND,
            "información del sistema",
            {"tool_id": "system.uname"},
        )
        task = self.alex.submit(action)
        if platform.system() == "Darwin":
            self.assertEqual(task.state, TaskState.SUCCEEDED, task.error)
            self.assertIn("Darwin", task.result["execution"]["stdout"])
            self.assertTrue(task.result["evidence"]["verified_process_exit"])
            journal = (Path(self.temp.name) / "data" / "journal.jsonl").read_text()
            self.assertNotIn("Darwin", journal)
            self.assertNotIn("stdout", journal)
        else:
            self.assertEqual(task.state, TaskState.FAILED)
            self.assertIn("sandbox", task.error)

    def test_unknown_command_never_executes(self) -> None:
        action = Action(
            ActionKind.RUN_COMMAND,
            "intento de comando arbitrario",
            {"tool_id": "shell.arbitrary", "args": ["touch", "hacked"]},
        )
        task = self.alex.submit(action)
        self.assertEqual(task.state, TaskState.FAILED)
        self.assertFalse((self.root / "hacked").exists())

    def test_stop_cancels_active_command(self) -> None:
        script = self.root / "long.py"
        self.root.mkdir(parents=True, exist_ok=True)
        script.write_text(
            "import pathlib,time\n"
            "pathlib.Path('started').write_text('yes')\n"
            "time.sleep(30)\n"
        )
        definition = CommandDefinition(
            "test.long",
            str(Path(sys.executable).resolve()),
            (str(script),),
            timeout_seconds=30,
            requires_sandbox=False,
        )
        runner = CommandRunner(
            self.root,
            catalog=CommandCatalog([definition]),
            sandbox=NoSandbox(),
        )
        self.alex.close()
        self.alex = Orchestrator(
            self.root,
            Path(self.temp.name) / "data",
            commands=runner,
        )
        action = Action(ActionKind.RUN_COMMAND, "proceso largo", {"tool_id": "test.long"})
        tasks = []
        thread = threading.Thread(target=lambda: tasks.append(self.alex.submit(action)))
        thread.start()
        marker = self.root / "started"
        deadline = time.monotonic() + 3
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(marker.exists())
        self.alex.stop()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(tasks[0].state, TaskState.CANCELLED)
        self.assertIn("cancelada", tasks[0].error)


if __name__ == "__main__":
    unittest.main()
