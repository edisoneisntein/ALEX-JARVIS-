"""Ejecutor secuencial sin shell, con salida acotada y cancelación real."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from ...contracts import Action, ActionKind, ToolResult
from .catalog import CommandCatalog, default_catalog
from .contracts import CommandDefinition, CommandRequest, CommandResult
from .sandbox import CommandSandbox, NoSandbox, SandboxUnavailable, default_sandbox


class CommandRunner:
    def __init__(
        self,
        workspace_root: str | Path,
        *,
        catalog: CommandCatalog | None = None,
        sandbox: CommandSandbox | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        if self.workspace_root == Path("/"):
            raise ValueError("El workspace de comandos no puede ser la raíz del sistema.")
        self.catalog = catalog or default_catalog()
        self.sandbox = sandbox or default_sandbox(self.workspace_root)
        self._execution_lock = threading.RLock()
        self._active_lock = threading.Lock()
        self._active: subprocess.Popen[bytes] | None = None
        self._stop_requested = threading.Event()
        self._results: dict[str, CommandResult] = {}

    def _cwd(self, relative: str) -> Path:
        current = self.workspace_root
        for part in Path(relative).parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise ValueError("No se permiten symlinks en cwd.")
        cwd = (self.workspace_root / relative).resolve()
        if not cwd.is_relative_to(self.workspace_root) or not cwd.is_dir():
            raise ValueError("cwd fuera del workspace o inexistente.")
        return cwd

    @staticmethod
    def _environment(definition: CommandDefinition, workspace: Path) -> dict[str, str]:
        home = workspace / ".alex" / "command-home"
        home.mkdir(parents=True, exist_ok=True)
        environment = {
            "PATH": "/usr/bin:/bin",
            "LANG": "C",
            "LC_ALL": "C",
            "HOME": str(home),
        }
        if definition.tool_id.startswith("git."):
            environment.update(
                {
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_OPTIONAL_LOCKS": "0",
                    "GIT_CEILING_DIRECTORIES": str(workspace.parent),
                }
            )
        return environment

    def run(self, request: CommandRequest) -> CommandResult:
        started = time.monotonic()
        tool_id = request.tool_id
        try:
            definition = self.catalog.get(tool_id)
            binding_hash = definition.binding_hash(request.cwd, request.extra_args)
            if self._stop_requested.is_set():
                return CommandResult(tool_id, False, binding_hash, cancelled=True, error="Ejecutor detenido.")
            arguments = definition.arguments(request.extra_args)
            executable = definition.resolve_executable()
            cwd = self._cwd(request.cwd)
            argv = [str(executable), *arguments]
            if definition.requires_sandbox:
                argv = self.sandbox.wrap(argv, cwd)
            environment = self._environment(definition, self.workspace_root)
        except (ValueError, SandboxUnavailable, OSError) as error:
            return CommandResult(tool_id, False, error=str(error))

        with self._execution_lock:
            if self._stop_requested.is_set():
                return CommandResult(tool_id, False, binding_hash, cancelled=True, error="Ejecutor detenido.")
            try:
                process = subprocess.Popen(
                    argv,
                    cwd=cwd,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    start_new_session=True,
                )
            except OSError as error:
                return CommandResult(tool_id, False, binding_hash, error=str(error))

            with self._active_lock:
                self._active = process
            stdout = bytearray()
            stderr = bytearray()
            truncated = threading.Event()

            def drain(stream, destination: bytearray) -> None:
                total = 0
                while True:
                    chunk = stream.read(65_536)
                    if not chunk:
                        break
                    total += len(chunk)
                    remaining = definition.max_output_bytes - len(destination)
                    if remaining > 0:
                        destination.extend(chunk[:remaining])
                    if total > definition.max_output_bytes:
                        truncated.set()
                stream.close()

            readers = [
                threading.Thread(target=drain, args=(process.stdout, stdout), daemon=True),
                threading.Thread(target=drain, args=(process.stderr, stderr), daemon=True),
            ]
            for reader in readers:
                reader.start()

            timed_out = False
            cancelled = False
            while process.poll() is None:
                if self._stop_requested.is_set():
                    cancelled = True
                    self._terminate_group(process)
                    break
                if time.monotonic() - started >= definition.timeout_seconds:
                    timed_out = True
                    self._terminate_group(process)
                    break
                time.sleep(0.02)

            try:
                returncode = process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._terminate_group(process)
                returncode = process.wait()
            for reader in readers:
                reader.join(timeout=2)
            descendants_terminated = any(reader.is_alive() for reader in readers)
            if descendants_terminated:
                self._terminate_group(process)
                for reader in readers:
                    reader.join(timeout=2)
            with self._active_lock:
                self._active = None
            cancelled = cancelled or self._stop_requested.is_set()

        error = None
        if timed_out:
            error = "Tiempo máximo excedido; grupo de procesos terminado."
        elif cancelled:
            error = "Ejecución cancelada por parada."
        elif descendants_terminated:
            error = "El comando dejó procesos descendientes; grupo terminado."
        elif returncode != 0:
            error = f"El comando terminó con código {returncode}."
        result = CommandResult(
            tool_id=tool_id,
            success=returncode == 0 and not timed_out and not cancelled and not descendants_terminated,
            binding_hash=binding_hash,
            returncode=returncode,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
            duration_ms=int((time.monotonic() - started) * 1000),
            timed_out=timed_out,
            cancelled=cancelled,
            truncated=truncated.is_set(),
            error=error,
            evidence={
                "process_exit_observed": True,
                "sandbox_required": definition.requires_sandbox,
                "network_allowed": False,
                "descendants_terminated": descendants_terminated,
            },
        )
        return result

    @staticmethod
    def _terminate_group(process: subprocess.Popen[bytes]) -> None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            return
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass

    def stop(self) -> None:
        self._stop_requested.set()
        with self._active_lock:
            active = self._active
        if active is not None:
            self._terminate_group(active)

    def resume(self) -> None:
        self._stop_requested.clear()

    def execute(self, action: Action) -> ToolResult:
        if action.kind != ActionKind.RUN_COMMAND:
            return ToolResult(success=False, error="Acción no válida para CommandRunner.")
        try:
            request = CommandRequest(
                tool_id=str(action.parameters["tool_id"]),
                extra_args=tuple(action.parameters.get("args", ())),
                cwd=str(action.parameters.get("cwd", ".")),
            )
        except (KeyError, TypeError, ValueError) as error:
            return ToolResult(success=False, error=str(error))
        result = self.run(request)
        self._results[action.id] = result
        return ToolResult(
            success=result.success,
            output=result.to_output(),
            evidence=result.evidence,
            error=result.error,
        )

    def verify(self, action: Action) -> ToolResult:
        result = self._results.get(action.id)
        if result is None or not result.evidence.get("process_exit_observed"):
            return ToolResult(success=False, error="No hay evidencia de finalización del proceso.")
        if result.returncode != 0 or result.timed_out or result.cancelled:
            return ToolResult(success=False, error="El proceso no terminó correctamente.")
        return ToolResult(
            success=True,
            evidence={"verified_process_exit": True, "returncode": result.returncode},
        )
