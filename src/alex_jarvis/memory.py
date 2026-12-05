"""Memoria local, persistente y auditable de ALEX.

El almacén usa únicamente SQLite (incluido FTS5). No infiere confianza a partir
 de repeticiones: una corrección crea un registro nuevo y conserva el anterior.
"""

from __future__ import annotations

import json
import math
import sqlite3
from enum import Enum
from os import PathLike
from pathlib import Path
from typing import Any, Iterable

from .contracts import DataClassification, new_id, utc_now


class MemoryKind(str, Enum):
    PROFILE = "profile"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROJECT = "project"
    OPERATIONAL = "operational"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    CORRECTED = "corrected"
    DELETED = "deleted"


Record = dict[str, Any]
_UNSET = object()


class MemoryStore:
    """Almacén SQLite de memorias con búsqueda de texto e historial local."""

    def __init__(self, path: str | PathLike[str]) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path)
        self._connection.row_factory = sqlite3.Row
        self._closed = False
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA secure_delete = ON")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._create_schema()

    def _create_schema(self) -> None:
        kinds = ", ".join(f"'{kind.value}'" for kind in MemoryKind)
        statuses = ", ".join(f"'{status.value}'" for status in MemoryStatus)
        classifications = ", ".join(
            f"'{classification.value}'" for classification in DataClassification
        )
        self._connection.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ({kinds})),
                content TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                provenance TEXT,
                confidence REAL NOT NULL CHECK (
                    confidence >= 0.0 AND confidence <= 1.0
                ),
                sensitivity TEXT NOT NULL CHECK (
                    sensitivity IN ({classifications})
                ),
                read_permissions TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ({statuses})),
                evidence_uri TEXT,
                replaced_by TEXT REFERENCES memories(id) ON DELETE SET NULL,
                replaces TEXT REFERENCES memories(id) ON DELETE SET NULL,
                CHECK (
                    (status = 'deleted' AND content IS NULL)
                    OR (status != 'deleted' AND content IS NOT NULL)
                )
            );

            CREATE INDEX IF NOT EXISTS memories_kind_status_idx
                ON memories(kind, status);
            CREATE INDEX IF NOT EXISTS memories_replaced_by_idx
                ON memories(replaced_by);

            CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                record_id UNINDEXED,
                content
            );
            """
        )
        self._connection.commit()

    @staticmethod
    def _validate_id(record_id: str) -> str:
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("record_id debe ser una cadena no vacía")
        if "\x00" in record_id:
            raise ValueError("record_id no puede contener NUL")
        return record_id

    @staticmethod
    def _validate_kind(kind: MemoryKind | str) -> MemoryKind:
        try:
            return kind if isinstance(kind, MemoryKind) else MemoryKind(kind)
        except (TypeError, ValueError) as error:
            raise ValueError(f"kind de memoria no válido: {kind!r}") from error

    @staticmethod
    def _validate_status(status: MemoryStatus | str) -> MemoryStatus:
        try:
            return status if isinstance(status, MemoryStatus) else MemoryStatus(status)
        except (TypeError, ValueError) as error:
            raise ValueError(f"status de memoria no válido: {status!r}") from error

    @staticmethod
    def _validate_content(content: str) -> str:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content debe ser una cadena no vacía")
        if "\x00" in content:
            raise ValueError("content no puede contener NUL")
        return content

    @staticmethod
    def _validate_confidence(confidence: float) -> float:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError("confidence debe ser un número entre 0 y 1")
        value = float(confidence)
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("confidence debe ser un número entre 0 y 1")
        return value

    @staticmethod
    def _validate_sensitivity(
        sensitivity: DataClassification | str,
    ) -> DataClassification:
        try:
            return (
                sensitivity
                if isinstance(sensitivity, DataClassification)
                else DataClassification(sensitivity)
            )
        except (TypeError, ValueError) as error:
            raise ValueError(f"sensitivity no válida: {sensitivity!r}") from error

    @staticmethod
    def _encode_provenance(provenance: str | dict[str, Any]) -> str:
        if not isinstance(provenance, (str, dict)):
            raise ValueError("provenance debe ser una cadena o un objeto JSON")
        if isinstance(provenance, str) and not provenance.strip():
            raise ValueError("provenance no puede estar vacía")
        try:
            return json.dumps(
                provenance, ensure_ascii=False, allow_nan=False, sort_keys=True
            )
        except (TypeError, ValueError) as error:
            raise ValueError("provenance debe ser serializable como JSON") from error

    @staticmethod
    def _encode_permissions(read_permissions: Iterable[str]) -> str:
        if isinstance(read_permissions, (str, bytes)):
            raise ValueError("read_permissions debe ser una colección de cadenas")
        try:
            permissions = list(read_permissions)
        except TypeError as error:
            raise ValueError(
                "read_permissions debe ser una colección de cadenas"
            ) from error
        if any(
            not isinstance(permission, str) or not permission.strip()
            for permission in permissions
        ):
            raise ValueError("cada read_permission debe ser una cadena no vacía")
        return json.dumps(permissions, ensure_ascii=False)

    @staticmethod
    def _validate_evidence_uri(evidence_uri: str | None) -> str | None:
        if evidence_uri is None:
            return None
        if not isinstance(evidence_uri, str) or not evidence_uri.strip():
            raise ValueError("evidence_uri debe ser una cadena no vacía o None")
        if "\x00" in evidence_uri:
            raise ValueError("evidence_uri no puede contener NUL")
        return evidence_uri

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("MemoryStore está cerrado")

    def _row_to_record(self, row: sqlite3.Row) -> Record:
        return {
            "id": row["id"],
            "kind": row["kind"],
            "content": row["content"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "provenance": (
                json.loads(row["provenance"])
                if row["provenance"] is not None
                else None
            ),
            "confidence": row["confidence"],
            "sensitivity": row["sensitivity"],
            "read_permissions": json.loads(row["read_permissions"]),
            "status": row["status"],
            "evidence_uri": row["evidence_uri"],
            "replaced_by": row["replaced_by"],
            "replaces": row["replaces"],
        }

    def _insert(
        self,
        *,
        kind: MemoryKind,
        content: str,
        provenance: str,
        confidence: float,
        sensitivity: DataClassification,
        read_permissions: str,
        evidence_uri: str | None,
        replaces: str | None = None,
    ) -> Record:
        record_id = new_id("mem")
        timestamp = utc_now()
        record = {
            "id": record_id,
            "kind": kind.value,
            "content": content,
            "created_at": timestamp,
            "updated_at": timestamp,
            "provenance": json.loads(provenance),
            "confidence": confidence,
            "sensitivity": sensitivity.value,
            "read_permissions": json.loads(read_permissions),
            "status": MemoryStatus.ACTIVE.value,
            "evidence_uri": evidence_uri,
            "replaced_by": None,
            "replaces": replaces,
        }
        self._connection.execute(
            """
            INSERT INTO memories (
                id, kind, content, created_at, updated_at, provenance,
                confidence, sensitivity, read_permissions, status,
                evidence_uri, replaced_by, replaces
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                kind.value,
                content,
                timestamp,
                timestamp,
                provenance,
                confidence,
                sensitivity.value,
                read_permissions,
                MemoryStatus.ACTIVE.value,
                evidence_uri,
                None,
                replaces,
            ),
        )
        self._connection.execute(
            "INSERT INTO memories_fts(record_id, content) VALUES (?, ?)",
            (record_id, content),
        )
        return record

    def save(
        self,
        kind: MemoryKind | str,
        content: str,
        *,
        provenance: str | dict[str, Any] = "unspecified",
        confidence: float = 0.5,
        sensitivity: DataClassification | str = DataClassification.LOCAL_ONLY,
        read_permissions: Iterable[str] = ("owner",),
        evidence_uri: str | None = None,
    ) -> Record:
        """Guarda una memoria activa sin modificar la confianza por repetición."""
        self._ensure_open()
        validated_kind = self._validate_kind(kind)
        validated_content = self._validate_content(content)
        encoded_provenance = self._encode_provenance(provenance)
        validated_confidence = self._validate_confidence(confidence)
        validated_sensitivity = self._validate_sensitivity(sensitivity)
        encoded_permissions = self._encode_permissions(read_permissions)
        validated_evidence = self._validate_evidence_uri(evidence_uri)
        with self._connection:
            return self._insert(
                kind=validated_kind,
                content=validated_content,
                provenance=encoded_provenance,
                confidence=validated_confidence,
                sensitivity=validated_sensitivity,
                read_permissions=encoded_permissions,
                evidence_uri=validated_evidence,
            )

    def get(self, record_id: str) -> Record | None:
        """Obtiene activa, corregida o tombstone; devuelve None si no existe."""
        self._ensure_open()
        validated_id = self._validate_id(record_id)
        row = self._connection.execute(
            "SELECT * FROM memories WHERE id = ?", (validated_id,)
        ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list(
        self,
        kind: MemoryKind | str | None = None,
        *,
        status: MemoryStatus | str | None = MemoryStatus.ACTIVE,
        limit: int | None = None,
    ) -> list[Record]:
        """Lista memorias; por defecto sólo activas. status=None incluye historial."""
        self._ensure_open()
        clauses: list[str] = []
        parameters: list[Any] = []
        if kind is not None:
            clauses.append("kind = ?")
            parameters.append(self._validate_kind(kind).value)
        if status is not None:
            clauses.append("status = ?")
            parameters.append(self._validate_status(status).value)
        sql = "SELECT * FROM memories"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, rowid DESC"
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise ValueError("limit debe ser un entero positivo o None")
            sql += " LIMIT ?"
            parameters.append(limit)
        rows = self._connection.execute(sql, parameters).fetchall()
        return [self._row_to_record(row) for row in rows]

    def search(
        self,
        query: str,
        *,
        kind: MemoryKind | str | None = None,
        include_corrected: bool = False,
        limit: int = 50,
    ) -> list[Record]:
        """Busca texto literal con FTS5; nunca devuelve memorias borradas."""
        self._ensure_open()
        validated_query = self._validate_content(query)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit debe ser un entero positivo")
        statuses = (MemoryStatus.ACTIVE.value, MemoryStatus.CORRECTED.value)
        allowed_statuses = statuses if include_corrected else statuses[:1]
        placeholders = ", ".join("?" for _ in allowed_statuses)
        clauses = [f"m.status IN ({placeholders})", "memories_fts MATCH ?"]
        parameters: list[Any] = [*allowed_statuses]
        # Las comillas convierten la entrada del usuario en una frase FTS literal.
        parameters.append('"' + validated_query.replace('"', '""') + '"')
        if kind is not None:
            clauses.append("m.kind = ?")
            parameters.append(self._validate_kind(kind).value)
        parameters.append(limit)
        rows = self._connection.execute(
            f"""
            SELECT m.*
            FROM memories_fts
            JOIN memories AS m ON m.id = memories_fts.record_id
            WHERE {' AND '.join(clauses)}
            ORDER BY bm25(memories_fts), m.created_at DESC, m.rowid DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def correct(
        self,
        record_id: str,
        content: str,
        *,
        provenance: str | dict[str, Any] | None = None,
        confidence: float | None = None,
        sensitivity: DataClassification | str | None = None,
        read_permissions: Iterable[str] | None = None,
        evidence_uri: str | None | object = _UNSET,
    ) -> Record:
        """Crea el reemplazo y marca el original como corrected, sin borrarlo."""
        self._ensure_open()
        validated_id = self._validate_id(record_id)
        validated_content = self._validate_content(content)
        with self._connection:
            row = self._connection.execute(
                "SELECT * FROM memories WHERE id = ?", (validated_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Memoria no encontrada: {validated_id}")
            if row["status"] != MemoryStatus.ACTIVE.value:
                raise ValueError("Sólo se puede corregir una memoria activa")
            old = self._row_to_record(row)
            encoded_provenance = self._encode_provenance(
                old["provenance"] if provenance is None else provenance
            )
            validated_confidence = self._validate_confidence(
                old["confidence"] if confidence is None else confidence
            )
            validated_sensitivity = self._validate_sensitivity(
                old["sensitivity"] if sensitivity is None else sensitivity
            )
            encoded_permissions = self._encode_permissions(
                old["read_permissions"]
                if read_permissions is None
                else read_permissions
            )
            validated_evidence = self._validate_evidence_uri(
                old["evidence_uri"] if evidence_uri is _UNSET else evidence_uri
            )
            replacement = self._insert(
                kind=MemoryKind(old["kind"]),
                content=validated_content,
                provenance=encoded_provenance,
                confidence=validated_confidence,
                sensitivity=validated_sensitivity,
                read_permissions=encoded_permissions,
                evidence_uri=validated_evidence,
                replaces=validated_id,
            )
            updated = self._connection.execute(
                """
                UPDATE memories
                SET status = ?, replaced_by = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (
                    MemoryStatus.CORRECTED.value,
                    replacement["id"],
                    utc_now(),
                    validated_id,
                    MemoryStatus.ACTIVE.value,
                ),
            )
            if updated.rowcount != 1:
                raise RuntimeError("La memoria cambió durante la corrección")
        return replacement

    def delete(self, record_id: str) -> bool:
        """Elimina contenido, evidencia e índice, conservando sólo un tombstone."""
        self._ensure_open()
        validated_id = self._validate_id(record_id)
        with self._connection:
            row = self._connection.execute(
                "SELECT status FROM memories WHERE id = ?", (validated_id,)
            ).fetchone()
            if row is None or row["status"] == MemoryStatus.DELETED.value:
                return False
            self._connection.execute(
                "DELETE FROM memories_fts WHERE record_id = ?", (validated_id,)
            )
            self._connection.execute(
                """
                UPDATE memories
                SET content = NULL, provenance = NULL, evidence_uri = NULL,
                    status = ?, updated_at = ?
                WHERE id = ?
                """,
                (MemoryStatus.DELETED.value, utc_now(), validated_id),
            )
        return True

    def purge_expired(self, kind: MemoryKind | str, cutoff: str, *, dry_run: bool = True) -> int:
        """Marca como borradas memorias antiguas del tipo autorizado."""
        self._ensure_open()
        validated_kind = self._validate_kind(kind)
        rows = self._connection.execute(
            "SELECT id FROM memories WHERE kind = ? AND created_at < ? AND status != ?",
            (validated_kind.value, cutoff, MemoryStatus.DELETED.value),
        ).fetchall()
        if not dry_run:
            for row in rows:
                self.delete(row[0])
        return len(rows)

    def purge_tombstones_before(self, cutoff: str, *, dry_run: bool = True) -> int:
        self._ensure_open()
        rows = self._connection.execute(
            "SELECT id FROM memories WHERE status = ? AND updated_at < ?",
            (MemoryStatus.DELETED.value, cutoff),
        ).fetchall()
        if not dry_run and rows:
            self._connection.executemany(
                "DELETE FROM memories WHERE id = ?", [(row[0],) for row in rows]
            )
            self._connection.commit()
        return len(rows)

    def export(self, path: str | PathLike[str] | None = None) -> str:
        """Exporta todo el historial como JSON; los tombstones tienen content=null."""
        self._ensure_open()
        rows = self._connection.execute(
            "SELECT * FROM memories ORDER BY created_at, rowid"
        ).fetchall()
        payload = json.dumps(
            [self._row_to_record(row) for row in rows],
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        if path is not None:
            destination = Path(path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(payload, encoding="utf-8")
        return payload

    def close(self) -> None:
        if not self._closed:
            self._connection.close()
            self._closed = True

    def __enter__(self) -> MemoryStore:
        self._ensure_open()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()
