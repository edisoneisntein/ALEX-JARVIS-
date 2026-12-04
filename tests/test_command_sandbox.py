from __future__ import annotations

import platform
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from alex_jarvis.tools.commands.sandbox import (
    MacOSSandbox,
    NoSandbox,
    SandboxUnavailable,
    UnavailableSandbox,
)


class SandboxTests(unittest.TestCase):
    def test_unavailable_fails_closed(self) -> None:
        with self.assertRaises(SandboxUnavailable):
            UnavailableSandbox().wrap(["/bin/echo", "no"], Path("."))

    def test_no_sandbox_is_explicit_test_seam(self) -> None:
        self.assertEqual(NoSandbox().wrap(["/bin/echo", "ok"], Path(".")), ["/bin/echo", "ok"])

    @unittest.skipUnless(
        platform.system() == "Darwin" and Path("/usr/bin/sandbox-exec").is_file(),
        "Requiere sandbox-exec de macOS",
    )
    def test_macos_profile_blocks_private_read_write_and_network(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            workspace = base / "workspace"
            workspace.mkdir()
            allowed = workspace / "allowed.txt"
            allowed.write_text("permitido")
            private = base / "private.txt"
            private.write_text("privado")
            sandbox = MacOSSandbox(workspace)

            read_allowed = subprocess.run(
                sandbox.wrap(["/bin/cat", "allowed.txt"], workspace),
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(read_allowed.returncode, 0, read_allowed.stderr)
            self.assertEqual(read_allowed.stdout, "permitido")

            read_private = subprocess.run(
                sandbox.wrap(["/bin/cat", str(private)], workspace),
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(read_private.returncode, 0)

            forbidden = workspace / "forbidden.txt"
            write = subprocess.run(
                sandbox.wrap(["/usr/bin/touch", str(forbidden)], workspace),
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(write.returncode, 0)
            self.assertFalse(forbidden.exists())

            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            try:
                network = subprocess.run(
                    sandbox.wrap(
                        [
                            sys.executable,
                            "-S",
                            "-c",
                            "import socket; socket.create_connection(('127.0.0.1', %d), 1)" % port,
                        ],
                        workspace,
                    ),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertNotEqual(network.returncode, 0)
            finally:
                listener.close()


if __name__ == "__main__":
    unittest.main()
