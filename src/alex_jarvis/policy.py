"""Política de autonomía y aprobaciones supervisadas de ALEX.

Las decisiones dependen exclusivamente de los campos estructurados de una
acción. En particular, ``description`` nunca concede ni amplía permisos.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from .contracts import (
    Action,
    ActionKind,
    AutonomyLevel,
    DataClassification,
    Decision,
    PolicyDecision,
    Task,
)


@dataclass(frozen=True, slots=True)
class Approval:
    """Aprobación de un solo uso vinculada a una tarea y acción exactas."""

    task_id: str
    binding_hash: str
    issued_at: float
    expires_at: float


class ApprovalLedger:
    """Ledger en memoria para aprobaciones y rechazos vinculados a acciones."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._approvals: dict[tuple[str, str], Approval] = {}
        self._rejections: set[tuple[str, str]] = set()
        self._lock = Lock()

    @staticmethod
    def _key(task: Task) -> tuple[str, str]:
        return task.id, task.action.binding_hash

    def grant_once(self, task: Task, ttl_seconds: float = 300) -> Approval:
        """Concede una aprobación que caduca y solo sirve para esta acción."""
        ttl = float(ttl_seconds)
        if not math.isfinite(ttl) or ttl < 0:
            raise ValueError("ttl_seconds debe ser finito y no negativo")

        key = self._key(task)
        issued_at = float(self._clock())
        approval = Approval(
            task_id=key[0],
            binding_hash=key[1],
            issued_at=issued_at,
            expires_at=issued_at + ttl,
        )
        with self._lock:
            self._approvals[key] = approval
        return approval

    def reject(self, task: Task) -> None:
        """Rechaza la acción exacta e invalida cualquier aprobación previa."""
        key = self._key(task)
        with self._lock:
            self._approvals.pop(key, None)
            self._rejections.add(key)

    def consume_once(self, task: Task) -> bool:
        """Consume una aprobación válida; nunca la permite reutilizar."""
        key = self._key(task)
        with self._lock:
            if key in self._rejections:
                self._approvals.pop(key, None)
                return False

            approval = self._approvals.pop(key, None)
            if approval is None:
                return False

        return float(self._clock()) < approval.expires_at

    def is_rejected(self, task: Task) -> bool:
        """Indica si esta tarea y esta acción exactas fueron rechazadas."""
        key = self._key(task)
        with self._lock:
            return key in self._rejections


class PolicyEngine:
    """Aplica la tabla de autonomía V1 y deniega los casos no seguros."""

    _POLICY = {
        ActionKind.READ_FILE: (AutonomyLevel.A0, Decision.ALLOW),
        ActionKind.RUN_COMMAND: (AutonomyLevel.A1, Decision.ALLOW),
        ActionKind.CREATE_FILE: (AutonomyLevel.A2, Decision.ALLOW),
        ActionKind.OVERWRITE_FILE: (AutonomyLevel.A3, Decision.ASK),
        ActionKind.DELETE_FILE: (AutonomyLevel.A3, Decision.ASK),
        ActionKind.SEND_EXTERNAL: (AutonomyLevel.A4, Decision.ASK),
        ActionKind.IRREVERSIBLE: (AutonomyLevel.A5, Decision.DENY),
    }

    def evaluate(self, action: Action) -> PolicyDecision:
        """Evalúa una acción sin inferir permisos de texto libre."""
        rule = self._POLICY.get(action.kind)
        if rule is None:
            return PolicyDecision(
                decision=Decision.DENY,
                level=AutonomyLevel.A5,
                reason="Acción desconocida: denegación segura por defecto.",
            )

        level, decision = rule
        if (
            action.kind == ActionKind.SEND_EXTERNAL
            and action.data_classification
            in {DataClassification.SECRET, DataClassification.LOCAL_ONLY}
        ):
            return PolicyDecision(
                decision=Decision.DENY,
                level=level,
                reason="Los datos SECRET y LOCAL_ONLY no pueden salir del equipo.",
            )

        return PolicyDecision(
            decision=decision,
            level=level,
            reason=f"Regla V1 para {action.kind.value}.",
        )
