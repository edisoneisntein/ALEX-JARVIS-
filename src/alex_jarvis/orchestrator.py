"""Orquestador secuencial con permisos, persistencia y verificación."""

from __future__ import annotations

import threading
from pathlib import Path

from .contracts import Action, ActionKind, Decision, Task, TaskState
from .journal import RunJournal
from .memory import MemoryStore
from .policy import ApprovalLedger, PolicyEngine
from .task_store import TaskStore
from .tools.commands.runner import CommandRunner
from .tools.files import WorkspaceFileTool


class Orchestrator:
    def __init__(
        self,
        workspace_root: str | Path,
        data_dir: str | Path | None = None,
        *,
        policy: PolicyEngine | None = None,
        approvals: ApprovalLedger | None = None,
        commands: CommandRunner | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(data_dir) if data_dir else self.workspace_root / ".alex"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = TaskStore(self.data_dir / "tasks.sqlite")
        self.memory = MemoryStore(self.data_dir / "memory.sqlite")
        self.journal = RunJournal(self.data_dir / "journal.jsonl")
        self.policy = policy or PolicyEngine()
        self.approvals = approvals or ApprovalLedger()
        self.files = WorkspaceFileTool(
            self.workspace_root, self.data_dir / "checkpoints"
        )
        self.commands = commands or CommandRunner(self.workspace_root)
        self._lock = threading.RLock()
        self._stopped = threading.Event()
        if self.store.get_meta("stopped") == "1":
            self._stopped.set()
        for task in self.store.recover_interrupted():
            self.journal.append(
                task.id,
                "recovery.interrupted",
                {"error": task.error},
            )

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()

    def submit(self, action: Action) -> Task:
        """Recibe una intención estructurada y la lleva hasta su siguiente estado."""
        with self._lock:
            task = Task(action=action)
            self.store.save(task)
            self.journal.append(
                task.id,
                "action.received",
                {"kind": action.kind.value, "binding_hash": action.binding_hash},
            )
            if self.stopped:
                return self._finish(task, TaskState.CANCELLED, "ALEX está detenido.")

            decision = self.policy.evaluate(action)
            self.journal.append(
                task.id,
                "policy.evaluated",
                {
                    "decision": decision.decision.value,
                    "level": decision.level.value,
                    "reason": decision.reason,
                },
            )
            if decision.decision == Decision.DENY:
                return self._finish(task, TaskState.BLOCKED, decision.reason)
            if decision.decision == Decision.ASK:
                task.state = TaskState.AWAITING_APPROVAL
                task.error = decision.reason
                self.store.save(task)
                self.journal.append(task.id, "approval.requested")
                return task
            return self._execute(task)

    def decide(self, task_id: str, decision: str) -> Task:
        """Aplica una decisión humana: solamente `once` o `reject`."""
        with self._lock:
            task = self._require_task(task_id)
            if task.state != TaskState.AWAITING_APPROVAL:
                raise ValueError("La tarea no está esperando aprobación.")
            if self.stopped:
                return self._finish(task, TaskState.CANCELLED, "ALEX está detenido.")
            if decision == "reject":
                self.approvals.reject(task)
                self.journal.append(task.id, "approval.rejected")
                return self._finish(task, TaskState.BLOCKED, "Acción rechazada por el usuario.")
            if decision != "once":
                raise ValueError("Decisión no válida: usa 'once' o 'reject'.")

            approval = self.approvals.grant_once(task)
            task.state = TaskState.APPROVED
            self.store.save(task)
            self.journal.append(
                task.id,
                "approval.granted",
                {
                    "binding_hash": approval.binding_hash,
                    "expires_at": approval.expires_at,
                },
            )
            return self._execute(task)

    def _execute(self, task: Task) -> Task:
        if self.stopped:
            return self._finish(task, TaskState.CANCELLED, "ALEX está detenido.")
        if task.state == TaskState.APPROVED and not self.approvals.consume_once(task):
            return self._finish(
                task,
                TaskState.BLOCKED,
                "La aprobación no es válida, caducó o ya fue utilizada.",
            )

        task.state = TaskState.RUNNING
        task.error = None
        self.store.save(task)
        self.journal.append(task.id, "execution.started")
        tool = self.commands if task.action.kind == ActionKind.RUN_COMMAND else self.files
        result = tool.execute(task.action)
        if not result.success:
            state = (
                TaskState.CANCELLED
                if self.stopped or result.output.get("cancelled")
                else TaskState.FAILED
            )
            return self._finish(task, state, result.error or "La herramienta falló.")

        task.state = TaskState.VERIFYING
        self.store.save(task)
        verification = tool.verify(task.action)
        if not verification.success:
            return self._finish(
                task,
                TaskState.FAILED,
                verification.error or "La verificación independiente falló.",
            )

        task.state = TaskState.SUCCEEDED
        task.result = {
            "execution": result.output,
            "evidence": {**result.evidence, **verification.evidence},
        }
        task.error = None
        self.store.save(task)
        journal_output = result.output
        if task.action.kind == ActionKind.RUN_COMMAND:
            journal_output = {
                key: value
                for key, value in result.output.items()
                if key not in {"stdout", "stderr"}
            }
        self.journal.append(
            task.id,
            "execution.succeeded",
            {"output": journal_output, "verification": verification.evidence},
        )
        return task

    def _finish(self, task: Task, state: TaskState, error: str | None) -> Task:
        task.state = state
        task.error = error
        self.store.save(task)
        self.journal.append(task.id, f"execution.{state.value}", {"error": error})
        return task

    def _require_task(self, task_id: str) -> Task:
        task = self.store.get(task_id)
        if task is None:
            raise ValueError("Tarea no encontrada.")
        return task

    def stop(self) -> None:
        """Bloquea nuevas acciones y cancela las que aún no han empezado."""
        self._stopped.set()
        self.commands.stop()
        self.store.set_meta("stopped", "1")
        self.journal.append(None, "control.stop_requested")
        with self._lock:
            for task in self.store.list():
                if task.state in {TaskState.AWAITING_APPROVAL, TaskState.APPROVED}:
                    self._finish(task, TaskState.CANCELLED, "Detenido por el usuario.")

    def resume(self) -> None:
        with self._lock:
            self.store.set_meta("stopped", "0")
            self.commands.resume()
            self._stopped.clear()
            self.journal.append(None, "control.resumed")

    def close(self) -> None:
        self.memory.close()
        self.store.close()
