"""Contratos de comandos controlados. No contienen ejecución de procesos."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...contracts import AutonomyLevel

TOOL_ID = re.compile(r"[a-z][a-z0-9_.-]{1,63}\Z")
SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|token|secret|api[_-]?key|authorization)(\s*[:=]\s*)([^\s,;]+)"
)
BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")


def redact_text(value: str) -> str:
    value = SECRET_ASSIGNMENT.sub(lambda match: match.group(1) + match.group(2) + "[REDACTED]", value)
    return BEARER.sub("Bearer [REDACTED]", value)


def _validate_argument(value: str, *, name: str = "argumento") -> str:
    if not isinstance(value, str) or not value or len(value) > 512 or "\x00" in value:
        raise ValueError(f"{name} vacío, demasiado largo o con NUL.")
    return value


@dataclass(frozen=True, slots=True)
class CommandDefinition:
    tool_id: str
    executable: str
    base_args: tuple[str, ...] = ()
    allow_paths: bool = False
    max_path_args: int = 0
    timeout_seconds: float = 5.0
    max_output_bytes: int = 65_536
    network_allowed: bool = False
    requires_sandbox: bool = True
    autonomy_level: AutonomyLevel = AutonomyLevel.A1

    def __post_init__(self) -> None:
        if not TOOL_ID.fullmatch(self.tool_id):
            raise ValueError("tool_id no válido.")
        if not self.executable.startswith("/") or "\x00" in self.executable:
            raise ValueError("El ejecutable debe ser una ruta absoluta válida.")
        object.__setattr__(self, "base_args", tuple(self.base_args))
        for arg in self.base_args:
            _validate_argument(arg)
        if not self.allow_paths and self.max_path_args:
            raise ValueError("max_path_args requiere allow_paths=True.")
        if self.allow_paths and not 0 <= self.max_path_args <= 10:
            raise ValueError("max_path_args debe estar entre 0 y 10.")
        if not math.isfinite(self.timeout_seconds) or not 0 < self.timeout_seconds <= 60:
            raise ValueError("timeout_seconds debe estar entre 0 y 60.")
        if not 1024 <= self.max_output_bytes <= 1_000_000:
            raise ValueError("max_output_bytes debe estar entre 1024 y 1000000.")
        if self.network_allowed:
            raise ValueError("La red está prohibida en el catálogo V1.")

    def arguments(self, extra_args: tuple[str, ...] = ()) -> tuple[str, ...]:
        extra_args = tuple(extra_args)
        if extra_args and not self.allow_paths:
            raise ValueError(f"{self.tool_id} no admite argumentos adicionales.")
        if len(extra_args) > self.max_path_args:
            raise ValueError(f"{self.tool_id} admite como máximo {self.max_path_args} rutas.")
        for value in extra_args:
            _validate_argument(value, name="ruta")
            path = Path(value)
            if path.is_absolute() or ".." in path.parts or value.startswith("-"):
                raise ValueError("Ruta no válida: debe ser relativa, sin flags ni traversal.")
        return (*self.base_args, *extra_args)

    def binding_hash(self, cwd: str, extra_args: tuple[str, ...] = ()) -> str:
        payload = {
            "tool_id": self.tool_id,
            "executable": self.executable,
            "arguments": self.arguments(extra_args),
            "cwd": cwd,
            "timeout_seconds": self.timeout_seconds,
            "max_output_bytes": self.max_output_bytes,
            "network_allowed": self.network_allowed,
            "requires_sandbox": self.requires_sandbox,
            "autonomy_level": self.autonomy_level.value,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def resolve_executable(self) -> Path:
        path = Path(self.executable)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Ejecutable desconocido, ausente o symlink.")
        stat = path.stat()
        if self.requires_sandbox and stat.st_mode & 0o022:
            raise ValueError("El ejecutable no debe tener permisos de escritura.")
        return path


@dataclass(frozen=True, slots=True)
class CommandRequest:
    tool_id: str
    extra_args: tuple[str, ...] = ()
    cwd: str = "."

    def __post_init__(self) -> None:
        object.__setattr__(self, "extra_args", tuple(self.extra_args))
        _validate_argument(self.cwd, name="cwd")
        path = Path(self.cwd)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("cwd debe ser una ruta relativa sin traversal.")


@dataclass(slots=True)
class CommandResult:
    tool_id: str
    success: bool
    binding_hash: str = ""
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    error: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_output(self) -> dict[str, Any]:
        return {
            "tool_id": self.tool_id,
            "success": self.success,
            "binding_hash": self.binding_hash,
            "returncode": self.returncode,
            "stdout": redact_text(self.stdout),
            "stderr": redact_text(self.stderr),
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "truncated": self.truncated,
            "error": self.error,
            "evidence": self.evidence,
        }
