from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from alex_jarvis.contracts import Action, ActionKind
from alex_jarvis.tools.commands.catalog import CommandCatalog, default_catalog
from alex_jarvis.tools.commands.contracts import CommandDefinition, CommandRequest
from alex_jarvis.tools.commands.runner import CommandRunner
from alex_jarvis.tools.commands.sandbox import NoSandbox, UnavailableSandbox


class CommandRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def script(self, name: str, content: str) -> Path:
        path = self.workspace / name
        path.write_text(content)
        return path

    def definition(
        self,
        script: Path,
        *args: str,
        timeout: float = 5,
        max_output: int = 65_536,
        requires_sandbox: bool = False,
    ) -> CommandDefinition:
        return CommandDefinition(
            "test.command",
            str(Path(sys.executable).resolve()),
            (str(script), *args),
            timeout_seconds=timeout,
            max_output_bytes=max_output,
            requires_sandbox=requires_sandbox,
        )

    def runner(self, definition: CommandDefinition, sandbox=None) -> CommandRunner:
        return CommandRunner(
            self.workspace,
            catalog=CommandCatalog([definition]),
            sandbox=sandbox or NoSandbox(),
        )

    def test_shell_text_is_literal_and_does_not_create_file(self) -> None:
        script = self.script("args.py", "import sys; print(sys.argv[1])")
        literal = "hello; touch hacked.txt"
        result = self.runner(self.definition(script, literal)).run(CommandRequest("test.command"))
        self.assertTrue(result.success, result.error)
        self.assertEqual(result.stdout.strip(), literal)
        self.assertFalse((self.workspace / "hacked.txt").exists())

    def test_child_gets_clean_environment(self) -> None:
        script = self.script(
            "env.py",
            "import os; print(os.environ.get('ALEX_TEST_SECRET', 'missing')); print(os.environ['HOME'])",
        )
        os.environ["ALEX_TEST_SECRET"] = "do-not-inherit"
        try:
            result = self.runner(self.definition(script)).run(CommandRequest("test.command"))
        finally:
            del os.environ["ALEX_TEST_SECRET"]
        self.assertTrue(result.success, result.error)
        self.assertIn("missing", result.stdout)
        self.assertNotIn("do-not-inherit", result.stdout)
        self.assertIn(str(self.workspace / ".alex" / "command-home"), result.stdout)

    def test_timeout_terminates_process(self) -> None:
        script = self.script("sleep.py", "import time; time.sleep(30)")
        result = self.runner(self.definition(script, timeout=0.15)).run(CommandRequest("test.command"))
        self.assertFalse(result.success)
        self.assertTrue(result.timed_out)
        self.assertLess(result.duration_ms, 10_000)

    def test_stop_terminates_whole_process_group(self) -> None:
        script = self.script(
            "parent.py",
            "import subprocess,sys,time,pathlib\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
            "pathlib.Path('child.pid').write_text(str(child.pid))\n"
            "time.sleep(30)\n",
        )
        runner = self.runner(self.definition(script, timeout=20))
        values = []
        thread = threading.Thread(target=lambda: values.append(runner.run(CommandRequest("test.command"))))
        thread.start()
        pid_file = self.workspace / "child.pid"
        deadline = time.monotonic() + 3
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(pid_file.exists(), "El hijo no llegó a iniciarse")
        child_pid = int(pid_file.read_text())
        runner.stop()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(values[0].cancelled)
        ps = subprocess.run(["/bin/ps", "-p", str(child_pid), "-o", "stat="], capture_output=True, text=True)
        self.assertTrue(ps.returncode != 0 or ps.stdout.strip().startswith("Z"), ps.stdout)

    def test_parent_exit_cannot_leave_live_child_or_fake_success(self) -> None:
        script = self.script(
            "orphan.py",
            "import subprocess,sys,pathlib\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
            "pathlib.Path('orphan.pid').write_text(str(child.pid))\n",
        )
        result = self.runner(self.definition(script, timeout=20)).run(CommandRequest("test.command"))
        self.assertFalse(result.success)
        self.assertIn("descendientes", result.error)
        child_pid = int((self.workspace / "orphan.pid").read_text())
        ps = subprocess.run(["/bin/ps", "-p", str(child_pid), "-o", "stat="], capture_output=True, text=True)
        self.assertTrue(ps.returncode != 0 or ps.stdout.strip().startswith("Z"), ps.stdout)

    def test_output_is_truncated_without_memory_growth(self) -> None:
        script = self.script("output.py", "import sys; sys.stdout.write('x' * 200000)")
        result = self.runner(self.definition(script, max_output=1024)).run(CommandRequest("test.command"))
        self.assertTrue(result.success, result.error)
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.stdout.encode()), 1024)

    def test_required_sandbox_unavailable_fails_closed(self) -> None:
        definition = CommandDefinition(
            "test.command",
            "/bin/echo",
            ("SHOULD_NOT_RUN",),
            requires_sandbox=True,
        )
        result = self.runner(definition, sandbox=UnavailableSandbox()).run(
            CommandRequest("test.command")
        )
        self.assertFalse(result.success)
        self.assertIn("sandbox", result.error)
        self.assertEqual(result.stdout, "")

    def test_stop_blocks_new_runs_until_resume(self) -> None:
        script = self.script("ok.py", "print('ok')")
        runner = self.runner(self.definition(script))
        runner.stop()
        stopped = runner.run(CommandRequest("test.command"))
        self.assertTrue(stopped.cancelled)
        runner.resume()
        resumed = runner.run(CommandRequest("test.command"))
        self.assertTrue(resumed.success)

    def test_action_wrapper_has_exit_evidence(self) -> None:
        script = self.script("ok.py", "print('ok')")
        runner = self.runner(self.definition(script))
        action = Action(ActionKind.RUN_COMMAND, "test", {"tool_id": "test.command"})
        result = runner.execute(action)
        self.assertTrue(result.success, result.error)
        verification = runner.verify(action)
        self.assertTrue(verification.success)
        self.assertEqual(verification.evidence["returncode"], 0)

    @unittest.skipUnless(platform.system() == "Darwin", "Git sandbox real de macOS")
    def test_real_git_diff_runs_sandboxed(self) -> None:
        git = default_catalog().get("git.diff").executable
        environment = {
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "HOME": str(self.workspace),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        subprocess.run([git, "init", "-q"], cwd=self.workspace, env=environment, check=True)
        document = self.workspace / "README.md"
        document.write_text("uno\n")
        subprocess.run([git, "add", "README.md"], cwd=self.workspace, env=environment, check=True)
        subprocess.run(
            [git, "-c", "user.name=ALEX Test", "-c", "user.email=alex@example.invalid", "commit", "-q", "-m", "init"],
            cwd=self.workspace,
            env=environment,
            check=True,
        )
        document.write_text("uno\ndos\n")
        runner = CommandRunner(self.workspace, catalog=default_catalog())
        result = runner.run(CommandRequest("git.diff", ("README.md",)))
        self.assertTrue(result.success, result.error)
        self.assertIn("+dos", result.stdout)

    def test_default_uname_runs_sandboxed_on_macos_and_fails_closed_elsewhere(self) -> None:
        runner = CommandRunner(self.workspace, catalog=default_catalog())
        result = runner.run(CommandRequest("system.uname"))
        if platform.system() == "Darwin":
            self.assertTrue(result.success, result.error)
            self.assertIn("Darwin", result.stdout)
            self.assertTrue(result.evidence["sandbox_required"])
        else:
            self.assertFalse(result.success)
            self.assertIn("sandbox", result.error)


if __name__ == "__main__":
    unittest.main()
