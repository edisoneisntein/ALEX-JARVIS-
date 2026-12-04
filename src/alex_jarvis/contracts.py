"""Contratos compartidos del núcleo de ALEX.

Los contratos describen intenciones estructuradas. El texto contenido en
archivos, páginas o resultados de herramientas nunca crea una autorización.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class ActionKind(str, Enum):
    READ_FILE = "file.read"
    CREATE_FILE = "file.create"
    OVERWRITE_FILE = "file.overwrite"
    DELETE_FILE = "file.delete"
    SEND_EXTERNAL = "external.send"
    IRREVERSIBLE = "external.irreversible"
    RUN_COMMAND = "command.run"


class AutonomyLevel(int, Enum):
    A0 = 0
    A1 = 1
    A2 = 2
    A3 = 3
    A4 = 4
    A5 = 5


class Decision(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class TaskState(str, Enum):
    RECEIVED = "received"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    RUNNING = "running"
    VERIFYING = "verifying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class DataClassification(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    PERSONAL = "personal"
    CONFIDENTIAL = "confidential"
    SECRET = "secret"
    LOCAL_ONLY = "local_only"


@dataclass(frozen=True, slots=True)
class Action:
    kind: ActionKind
    description: str
    parameters: dict[str, Any]
    destination: str | None = None
    data_classification: DataClassification = DataClassification.LOCAL_ONLY
    reversible: bool = True
    id: str = field(default_factory=lambda: new_id("act"))
    created_at: str = field(default_factory=utc_now)

    def binding_payload(self) -> dict[str, Any]:
        """Datos exactos a los que se vincula una aprobación."""
        return {
            "kind": self.kind.value,
            "parameters": self.parameters,
            "destination": self.destination,
            "data_classification": self.data_classification.value,
            "reversible": self.reversible,
        }

    @property
    def binding_hash(self) -> str:
        canonical = json.dumps(
            self.binding_payload(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    decision: Decision
    level: AutonomyLevel
    reason: str


@dataclass(frozen=True, slots=True)
class ToolResult:
    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass(slots=True)
class Task:
    action: Action
    state: TaskState = TaskState.RECEIVED
    id: str = field(default_factory=lambda: new_id("task"))
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state.value,
            "action": {
                "id": self.action.id,
                "kind": self.action.kind.value,
                "description": self.action.description,
                "parameters": self.action.parameters,
                "destination": self.action.destination,
                "data_classification": self.action.data_classification.value,
                "reversible": self.action.reversible,
                "created_at": self.action.created_at,
            },
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Task:
        action_value = value["action"]
        action = Action(
            id=action_value["id"],
            kind=ActionKind(action_value["kind"]),
            description=action_value["description"],
            parameters=action_value["parameters"],
            destination=action_value.get("destination"),
            data_classification=DataClassification(
                action_value["data_classification"]
            ),
            reversible=action_value["reversible"],
            created_at=action_value["created_at"],
        )
        return cls(
            id=value["id"],
            action=action,
            state=TaskState(value["state"]),
            result=value.get("result"),
            error=value.get("error"),
            created_at=value["created_at"],
            updated_at=value["updated_at"],
        )
