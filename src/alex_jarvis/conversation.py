"""Ciclo completo: intención → propuesta → política → ejecución → auditoría."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from .contracts import Action, ActionKind, DataClassification, Task, TaskState
from .memory_service import MemoryService, stricter_classification
from .orchestrator import Orchestrator
from .roles import AuditReport, AuditorRole, CoordinatorRole
from .router import ModelRouter


class ConversationStatus(str, Enum):
    COMPLETED = "completed"
    AWAITING_APPROVAL = "awaiting_approval"
    INACTIVE = "inactive"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"
    AUDIT_REJECTED = "audit_rejected"


@dataclass(frozen=True, slots=True)
class ConversationResult:
    status: ConversationStatus
    message: str
    action: Action | None = None
    task: Task | None = None
    audit: AuditReport | None = None
    model_response: dict[str, Any] | None = None
    memory: dict[str, Any] | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "message": self.message,
            "proposal": Task(action=self.action).to_dict()["action"] if self.action else None,
            "task": {
                "id": self.task.id,
                "state": self.task.state.value,
                "error": self.task.error,
                "result": self.task.result,
            } if self.task else None,
            "audit": {
                "accepted": self.audit.accepted,
                "reason": self.audit.reason,
                "evidence": self.audit.evidence,
            } if self.audit else None,
            "model_response": self.model_response,
            "memory": self.memory,
            "task_created": self.task is not None,
            "verified": self.audit.accepted if self.audit else False,
        }


class ConversationService:
    def __init__(self, router: ModelRouter, orchestrator: Orchestrator) -> None:
        self.router = router
        self.orchestrator = orchestrator
        self.coordinator = CoordinatorRole(router)
        self.auditor = AuditorRole()
        self.memory = MemoryService(orchestrator.memory)

    def act(
        self,
        intention: str,
        *,
        data_classification: DataClassification = DataClassification.LOCAL_ONLY,
        use_memory: bool = False,
        memory_query: str | None = None,
    ) -> ConversationResult:
        effective_classification = data_classification
        memory_metadata = None
        enriched_intention = intention
        if use_memory:
            context = self.memory.context_for_model(memory_query or intention, self.router)
            memory_metadata = context.metadata()
            if context.records:
                enriched_intention += context.prompt()
                effective_classification = stricter_classification(
                    effective_classification,
                    context.required_classification,
                )
        proposal = self.coordinator.propose(
            enriched_intention,
            data_classification=effective_classification,
        )
        model_response = proposal.response.to_public_dict() if proposal.response else None
        if not proposal.active or proposal.action is None:
            return ConversationResult(
                ConversationStatus.INACTIVE,
                proposal.error or "No se pudo construir una acción válida.",
                model_response=model_response,
                memory=memory_metadata,
            )
        self.orchestrator.journal.append(
            None,
            "conversation.proposal_validated",
            {
                "kind": proposal.action.kind.value,
                "binding_hash": proposal.action.binding_hash,
            },
        )
        task = self.orchestrator.submit(proposal.action)
        return self._after_task(task, model_response, memory_metadata)

    def decide(self, task_id: str, decision: str) -> ConversationResult:
        task = self.orchestrator.decide(task_id, decision)
        return self._after_task(task)

    def audit_task(self, task: Task) -> AuditReport:
        verifier = (
            self.orchestrator.commands.verify
            if task.action.kind == ActionKind.RUN_COMMAND
            else self.orchestrator.files.verify
        )
        return self.auditor.review(task, verifier)

    def _after_task(
        self,
        task: Task,
        model_response: dict[str, Any] | None = None,
        memory: dict[str, Any] | None = None,
    ) -> ConversationResult:
        if task.state == TaskState.SUCCEEDED:
            audit = self.audit_task(task)
            if not audit.accepted:
                task.state = TaskState.FAILED
                task.error = audit.reason
                self.orchestrator.store.save(task)
                self.orchestrator.journal.append(
                    task.id,
                    "audit.rejected",
                    {"reason": audit.reason, "evidence": audit.evidence},
                )
                return ConversationResult(
                    ConversationStatus.AUDIT_REJECTED,
                    audit.reason,
                    task.action,
                    task,
                    audit,
                    model_response,
                    memory,
                )
            self.orchestrator.journal.append(
                task.id,
                "audit.accepted",
                {"evidence": audit.evidence},
            )
            return ConversationResult(
                ConversationStatus.COMPLETED,
                "Acción completada y verificada por evidencia independiente.",
                task.action,
                task,
                audit,
                model_response,
                memory,
            )
        if task.state == TaskState.AWAITING_APPROVAL:
            return ConversationResult(
                ConversationStatus.AWAITING_APPROVAL,
                f"La acción necesita aprobación humana: task_id={task.id}",
                task.action,
                task,
                model_response=model_response,
                memory=memory,
            )
        if task.state == TaskState.BLOCKED:
            return ConversationResult(
                ConversationStatus.BLOCKED,
                task.error or "Acción bloqueada.",
                task.action,
                task,
                model_response=model_response,
                memory=memory,
            )
        if task.state == TaskState.CANCELLED:
            return ConversationResult(
                ConversationStatus.CANCELLED,
                task.error or "Acción cancelada.",
                task.action,
                task,
                model_response=model_response,
                memory=memory,
            )
        return ConversationResult(
            ConversationStatus.FAILED,
            task.error or "La acción falló.",
            task.action,
            task,
            model_response=model_response,
            memory=memory,
        )
