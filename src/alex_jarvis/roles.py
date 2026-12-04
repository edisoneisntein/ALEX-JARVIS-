"""Roles lógicos secuenciales; proponer no es ejecutar y auditar exige evidencia."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .contracts import Action, ActionKind, DataClassification, Task, TaskState, ToolResult
from .router import ModelRequest, ModelResponse, ModelRouter

_ALLOWED_COORDINATOR_FIELDS = {"kind", "description", "parameters", "destination"}


@dataclass(frozen=True, slots=True)
class CoordinatorResult:
    active: bool
    action: Action | None = None
    response: ModelResponse | None = None
    error: str | None = None


class CoordinatorRole:
    def __init__(self, router: ModelRouter) -> None:
        self.router = router

    def propose(
        self,
        intention: str,
        *,
        data_classification: DataClassification = DataClassification.LOCAL_ONLY,
    ) -> CoordinatorResult:
        if not intention.strip():
            return CoordinatorResult(False, error="La intención está vacía.")
        schema = (
            "Devuelve exclusivamente un objeto JSON con estas claves: "
            "kind (file.create|file.overwrite|file.read|command.run), "
            "parameters (objeto), description (texto opcional), destination (texto o null). "
            "Para file.create/file.overwrite usa parameters={\"path\":\"nombre.txt\",\"content\":\"contenido\"}; "
            "para file.read usa parameters={\"path\":\"nombre.txt\"}; "
            "para command.run usa parameters={\"tool_id\":\"id_del_catalogo\",\"args\":[],\"cwd\":\".\"}. "
            "No ejecutes nada. No añadas claves ni explicaciones. Intención:\n" + intention
        )
        response = self.router.route(
            ModelRequest(schema, data_classification=data_classification)
        )
        if not response.active:
            return CoordinatorResult(False, response=response, error=response.message)
        try:
            value = self._parse(response.text or "")
            action = self._action(value, data_classification)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return CoordinatorResult(
                False,
                response=response,
                error=f"Propuesta inválida del modelo: {error}",
            )
        return CoordinatorResult(True, action=action, response=response)

    @staticmethod
    def _parse(text: str) -> dict[str, Any]:
        candidate = text.strip()
        if candidate.startswith("```") and candidate.endswith("```"):
            lines = candidate.splitlines()
            if lines[0].strip().lower() not in {"```json", "```"}:
                raise ValueError("Formato markdown no admitido.")
            candidate = "\n".join(lines[1:-1]).strip()
        value = json.loads(candidate)
        if not isinstance(value, dict):
            raise ValueError("La propuesta debe ser un objeto JSON.")
        unknown = set(value) - _ALLOWED_COORDINATOR_FIELDS
        if unknown:
            raise ValueError(f"Claves no permitidas: {sorted(unknown)}")
        return value

    @staticmethod
    def _action(value: dict[str, Any], classification: DataClassification) -> Action:
        kind = ActionKind(value["kind"])
        parameters = value["parameters"]
        if not isinstance(parameters, dict):
            raise ValueError("parameters debe ser un objeto.")
        CoordinatorRole._validate_parameters(kind, parameters)
        description = value.get("description", "Propuesta del coordinador")
        destination = value.get("destination")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("description debe ser texto no vacío.")
        if destination is not None and not isinstance(destination, str):
            raise ValueError("destination debe ser texto o null.")
        return Action(
            kind=kind,
            description=description,
            parameters=parameters,
            destination=destination,
            data_classification=classification,
            reversible=kind != ActionKind.IRREVERSIBLE,
        )

    @staticmethod
    def _validate_parameters(kind: ActionKind, parameters: dict[str, Any]) -> None:
        if kind in {ActionKind.CREATE_FILE, ActionKind.OVERWRITE_FILE}:
            if not isinstance(parameters.get("path"), str) or not parameters["path"].strip():
                raise ValueError("file.create/overwrite requiere parameters.path.")
            if not isinstance(parameters.get("content"), str):
                raise ValueError("file.create/overwrite requiere parameters.content textual.")
        elif kind == ActionKind.READ_FILE:
            if not isinstance(parameters.get("path"), str) or not parameters["path"].strip():
                raise ValueError("file.read requiere parameters.path.")
        elif kind == ActionKind.RUN_COMMAND:
            if not isinstance(parameters.get("tool_id"), str) or not parameters["tool_id"].strip():
                raise ValueError("command.run requiere parameters.tool_id.")
            args = parameters.get("args", [])
            if not isinstance(args, (list, tuple)) or any(not isinstance(arg, str) for arg in args):
                raise ValueError("command.run.args debe ser una lista de textos.")
            cwd = parameters.get("cwd", ".")
            if not isinstance(cwd, str) or not cwd.strip():
                raise ValueError("command.run.cwd debe ser textual.")


@dataclass(frozen=True, slots=True)
class AuditReport:
    accepted: bool
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


class AuditorRole:
    """Auditor determinista: un modelo no sustituye la evidencia independiente."""

    def review(
        self,
        task: Task,
        verifier: Callable[[Action], ToolResult],
    ) -> AuditReport:
        if task.state != TaskState.SUCCEEDED:
            return AuditReport(False, "La tarea no está marcada como exitosa.")
        try:
            result = verifier(task.action)
        except Exception as error:
            return AuditReport(False, f"El verificador independiente falló: {error}")
        if not result.success:
            return AuditReport(
                False,
                result.error or "La evidencia independiente no confirma el resultado.",
                result.evidence,
            )
        if not result.evidence:
            return AuditReport(False, "No hay evidencia independiente suficiente.")
        return AuditReport(True, "Resultado confirmado por evidencia independiente.", result.evidence)
