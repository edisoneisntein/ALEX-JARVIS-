"""Aislamiento de comandos; nunca degrada sandbox a ejecución directa."""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Protocol, Sequence

SANDBOX_EXEC = Path("/usr/bin/sandbox-exec")


class SandboxUnavailable(RuntimeError):
    pass


class CommandSandbox(Protocol):
    def wrap(self, argv: Sequence[str], cwd: Path) -> list[str]: ...


def _scheme_path(path: Path) -> str:
    return json.dumps(str(path), ensure_ascii=False)


def _canonical_macos_path(path: Path) -> Path:
    value = str(path)
    for alias, target in (("/var", "/private/var"), ("/tmp", "/private/tmp"), ("/etc", "/private/etc")):
        if value == alias or value.startswith(alias + "/"):
            return Path(target + value[len(alias):])
    return path


class MacOSSandbox:
    """Perfil deny-by-default para comandos de lectura sin red."""

    def __init__(self, workspace_root: str | Path) -> None:
        raw = Path(workspace_root).absolute()
        resolved = Path(workspace_root).resolve()
        self.workspace_root = _canonical_macos_path(resolved)
        self.workspace_aliases = {raw, resolved, self.workspace_root}
        if self.workspace_root == Path("/"):
            raise ValueError("El workspace sandbox no puede ser la raíz del sistema.")
        self.executable = SANDBOX_EXEC
        if not self.executable.is_file() or self.executable.is_symlink():
            raise SandboxUnavailable("sandbox-exec no está disponible como archivo absoluto.")

    def profile(self) -> str:
        workspace = " ".join(
            f"(subpath {_scheme_path(path)})" for path in sorted(self.workspace_aliases)
        )
        read_paths = [
            "/usr",
            "/bin",
            "/System",
            "/Library",
            "/private/etc",
            "/dev",
        ]
        reads = " ".join(f"(subpath {_scheme_path(Path(path))})" for path in read_paths)
        return (
            "(version 1) "
            "(deny default) "
            "(allow process*) "
            f"(allow file-read* (literal \"/\") {reads} {workspace}) "
            "(allow file-write* (literal \"/dev/null\")) "
            "(allow sysctl-read) "
            "(allow mach-lookup)"
        )

    def wrap(self, argv: Sequence[str], cwd: Path) -> list[str]:
        del cwd  # El perfil siempre se limita al workspace configurado.
        return [str(self.executable), "-p", self.profile(), *argv]


class UnavailableSandbox:
    def wrap(self, argv: Sequence[str], cwd: Path) -> list[str]:
        raise SandboxUnavailable(
            "Esta herramienta requiere sandbox y no hay uno disponible en este sistema."
        )


class NoSandbox:
    """Solo para herramientas de tests que explícitamente no requieren sandbox."""

    def wrap(self, argv: Sequence[str], cwd: Path) -> list[str]:
        return list(argv)


def default_sandbox(workspace_root: str | Path) -> CommandSandbox:
    if platform.system() == "Darwin" and SANDBOX_EXEC.is_file():
        try:
            return MacOSSandbox(workspace_root)
        except (SandboxUnavailable, ValueError):
            pass
    return UnavailableSandbox()
