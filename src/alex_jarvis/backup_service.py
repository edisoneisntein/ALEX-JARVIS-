"""Backups consistentes, verificables y restauración reversible de A.L.E.X."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .contracts import utc_now

REQUIRED_FILES = ("tasks.sqlite", "memory.sqlite", "journal.jsonl")
MANIFEST = "manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class BackupVerification:
    valid: bool
    errors: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RestoreReport:
    restored_to: str
    previous_data: str | None


class BackupService:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)

    @staticmethod
    def _sqlite_backup(source_path: Path, destination_path: Path) -> None:
        source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
        destination = sqlite3.connect(destination_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

    def create_backup(self, destination: str | Path | None = None) -> Path:
        if destination is None:
            destination = self.data_dir / "backups" / f"{uuid.uuid4().hex}"
        destination = Path(destination)
        if destination.exists():
            raise ValueError("El destino del backup ya existe; no se sobrescribe.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = destination.parent / f".backup-staging-{uuid.uuid4().hex}"
        staging.mkdir()
        try:
            for name in ("tasks.sqlite", "memory.sqlite"):
                source = self.data_dir / name
                if not source.is_file():
                    raise FileNotFoundError(f"Falta la base requerida: {name}")
                self._sqlite_backup(source, staging / name)
            journal = self.data_dir / "journal.jsonl"
            if journal.exists():
                shutil.copyfile(journal, staging / "journal.jsonl")
            else:
                (staging / "journal.jsonl").write_text("", encoding="utf-8")

            manifest = {
                "format": "alex-backup-v1",
                "application_version": __version__,
                "created_at": utc_now(),
                "files": {
                    name: {
                        "sha256": sha256_file(staging / name),
                        "bytes": (staging / name).stat().st_size,
                    }
                    for name in REQUIRED_FILES
                },
            }
            (staging / MANIFEST).write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(staging, destination)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return destination

    @staticmethod
    def verify_backup(backup_dir: str | Path) -> BackupVerification:
        backup_dir = Path(backup_dir)
        errors: list[str] = []
        manifest_path = backup_dir / MANIFEST
        if not manifest_path.is_file():
            return BackupVerification(False, ("Falta manifest.json.",))
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            return BackupVerification(False, (f"Manifiesto inválido: {error}",))
        if manifest.get("format") != "alex-backup-v1":
            errors.append("Formato de backup no soportado.")
        expected = {*REQUIRED_FILES, MANIFEST}
        actual = {path.name for path in backup_dir.iterdir() if path.is_file()}
        for name in sorted(expected - actual):
            errors.append(f"Falta {name}.")
        for name in sorted(actual - expected):
            errors.append(f"Archivo no permitido: {name}.")
        for name in REQUIRED_FILES:
            path = backup_dir / name
            metadata = manifest.get("files", {}).get(name, {})
            if not path.is_file():
                continue
            if path.stat().st_size != metadata.get("bytes"):
                errors.append(f"Tamaño alterado: {name}.")
            if sha256_file(path) != metadata.get("sha256"):
                errors.append(f"Hash alterado: {name}.")
        return BackupVerification(not errors, tuple(errors))

    def restore_backup(
        self,
        backup_dir: str | Path,
        *,
        overwrite: bool = False,
    ) -> RestoreReport:
        backup_dir = Path(backup_dir)
        verification = self.verify_backup(backup_dir)
        if not verification.valid:
            raise ValueError("Backup inválido: " + "; ".join(verification.errors))
        destination = self.data_dir
        if destination.exists() and any(destination.iterdir()) and not overwrite:
            raise ValueError("El destino contiene datos; restaurar requiere overwrite explícito.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = destination.parent / f".restore-staging-{uuid.uuid4().hex}"
        staging.mkdir()
        previous: Path | None = None
        try:
            for name in (*REQUIRED_FILES, MANIFEST):
                shutil.copyfile(backup_dir / name, staging / name)
            if destination.exists():
                if any(destination.iterdir()):
                    previous = destination.parent / f"{destination.name}.pre-restore-{uuid.uuid4().hex}"
                    os.replace(destination, previous)
                else:
                    destination.rmdir()
            os.replace(staging, destination)
            restored = self.verify_backup(destination)
            if not restored.valid:
                raise ValueError("La verificación posterior a restaurar falló: " + "; ".join(restored.errors))
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            if previous is not None:
                if destination.exists():
                    shutil.rmtree(destination, ignore_errors=True)
                os.replace(previous, destination)
            raise
        return RestoreReport(str(destination), str(previous) if previous else None)
