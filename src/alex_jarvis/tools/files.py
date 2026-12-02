"""Escritura de archivos confinada a un workspace y verificada contra disco."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from ..contracts import Action, ActionKind, ToolResult

MAX_CONTENT_BYTES = 1_000_000


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class WorkspaceFileTool:
    def __init__(self, root: str | Path, checkpoint_dir: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, value: str) -> Path:
        if not value or "\x00" in value:
            raise ValueError("Ruta vacía o no válida.")
        relative = Path(value)
        if relative.is_absolute():
            raise ValueError("Solo se permiten rutas relativas al workspace.")
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise ValueError("No se permiten symlinks en la ruta de escritura.")
        candidate = (self.root / relative).resolve(strict=False)
        if not candidate.is_relative_to(self.root):
            raise ValueError("La ruta sale del workspace autorizado.")
        return candidate

    def _validated_content(self, action: Action) -> tuple[Path, bytes]:
        path = self._resolve(str(action.parameters.get("path", "")))
        content = action.parameters.get("content")
        if not isinstance(content, str):
            raise ValueError("content debe ser texto UTF-8.")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_CONTENT_BYTES:
            raise ValueError("El contenido supera el límite de 1 MB.")
        return path, encoded

    def execute(self, action: Action) -> ToolResult:
        try:
            path, content = self._validated_content(action)
            if action.kind == ActionKind.CREATE_FILE:
                return self._create(path, content)
            if action.kind == ActionKind.OVERWRITE_FILE:
                return self._overwrite(path, content)
            return ToolResult(success=False, error=f"Acción no implementada: {action.kind.value}")
        except (OSError, ValueError) as error:
            return ToolResult(success=False, error=str(error))

    def _create(self, path: Path, content: bytes) -> ToolResult:
        if path.exists():
            return ToolResult(success=False, error="El archivo ya existe; requiere overwrite y aprobación.")
        path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        descriptor = os.open(path, flags, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return ToolResult(
            success=True,
            output={"path": str(path.relative_to(self.root)), "bytes": len(content)},
            evidence={"created": True, "sha256": sha256_bytes(content)},
        )

    def _overwrite(self, path: Path, content: bytes) -> ToolResult:
        if not path.exists() or not path.is_file():
            return ToolResult(success=False, error="El archivo a sobrescribir no existe.")
        previous = path.read_bytes()
        checkpoint = self.checkpoint_dir / f"{uuid.uuid4().hex}.bak"
        shutil.copy2(path, checkpoint)
        descriptor, temporary_name = tempfile.mkstemp(dir=path.parent, prefix=".alex-")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
        return ToolResult(
            success=True,
            output={"path": str(path.relative_to(self.root)), "bytes": len(content)},
            evidence={
                "checkpoint": str(checkpoint),
                "before_sha256": sha256_bytes(previous),
                "after_sha256": sha256_bytes(content),
            },
        )

    def verify(self, action: Action) -> ToolResult:
        """Comprobación independiente del mensaje de éxito de execute."""
        try:
            path, expected = self._validated_content(action)
            if not path.is_file():
                return ToolResult(success=False, error="Verificación fallida: el archivo no existe.")
            actual = path.read_bytes()
            if actual != expected:
                return ToolResult(success=False, error="Verificación fallida: contenido distinto.")
            return ToolResult(
                success=True,
                evidence={
                    "verified_against_disk": True,
                    "sha256": sha256_bytes(actual),
                    "bytes": len(actual),
                },
            )
        except (OSError, ValueError) as error:
            return ToolResult(success=False, error=str(error))
