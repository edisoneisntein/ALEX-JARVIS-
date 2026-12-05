"""CLI local de demostración y control. No incorpora todavía un modelo de IA."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .backup_service import BackupService
from .contracts import Action, ActionKind, DataClassification, Task, TaskState
from .conversation import ConversationService, ConversationStatus
from .memory import MemoryKind
from .memory_service import MemoryService
from .orchestrator import Orchestrator
from .retention import RetentionPolicy, RetentionService
from .roles import CoordinatorRole
from .router import ModelRouter, OllamaProvider, OpenAICompatibleProvider, RemoteConsent


def public_task(task: Task) -> dict[str, object]:
    return {
        "id": task.id,
        "state": task.state.value,
        "error": task.error,
        "result": task.result,
    }


def print_task(task: Task) -> None:
    print(json.dumps(public_task(task), ensure_ascii=False, indent=2))


def add_model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--provider",
        choices=("offline", "ollama", "remote"),
        default=os.environ.get("ALEX_MODEL_MODE", "offline"),
    )
    parser.add_argument("--model", default=os.environ.get("ALEX_MODEL_NAME"))
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("ALEX_OLLAMA_URL", "http://127.0.0.1:11434"),
    )
    parser.add_argument("--remote-url", default=os.environ.get("ALEX_REMOTE_URL"))
    parser.add_argument("--api-key-env", default=os.environ.get("ALEX_REMOTE_API_KEY_ENV"))
    parser.add_argument("--remote-consent", action="store_true")
    parser.add_argument(
        "--classification",
        choices=tuple(item.value for item in DataClassification),
        default=DataClassification.LOCAL_ONLY.value,
    )


def router_from_args(args: argparse.Namespace) -> ModelRouter:
    if args.provider == "offline":
        return ModelRouter.offline()
    if not args.model:
        raise ValueError("Debes indicar --model o ALEX_MODEL_NAME.")
    if args.provider == "ollama":
        return ModelRouter(OllamaProvider(args.model, base_url=args.ollama_url))
    if not args.remote_url or not args.api_key_env:
        raise ValueError("El remoto requiere --remote-url y --api-key-env.")
    if not args.remote_consent:
        raise ValueError("El remoto requiere consentimiento explícito con --remote-consent.")
    classification = DataClassification(args.classification)
    consent = RemoteConsent(
        True,
        args.remote_url,
        frozenset({classification}),
    )
    return ModelRouter(
        OpenAICompatibleProvider(
            args.model,
            base_url=args.remote_url,
            api_key_env=args.api_key_env,
            consent=consent,
            allow_insecure_loopback=True,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alex")
    parser.add_argument("--workspace", default=".", help="Directorio local autorizado.")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("create", "overwrite"):
        command = sub.add_parser(name)
        command.add_argument("path")
        command.add_argument("--content", required=True)

    for name in ("approve", "reject"):
        command = sub.add_parser(name)
        command.add_argument("task_id")

    run = sub.add_parser("run", help="Ejecutar una herramienta del catálogo, nunca una shell.")
    run.add_argument("tool_id")
    run.add_argument("args", nargs="*")
    run.add_argument("--cwd", default=".")

    for name in ("stop", "resume", "demo", "tools"):
        sub.add_parser(name)

    status = sub.add_parser("ai-status", help="Estado del proveedor de IA, sin generar texto.")
    add_model_options(status)
    propose = sub.add_parser("propose", help="Proponer una Action sin ejecutarla.")
    propose.add_argument("intention")
    add_model_options(propose)
    act = sub.add_parser("act", help="Proponer, autorizar, ejecutar y auditar una acción.")
    act.add_argument("intention")
    act.add_argument("--use-memory", action="store_true")
    add_model_options(act)

    remember = sub.add_parser("remember")
    remember.add_argument("content")
    remember.add_argument("--kind", choices=tuple(item.value for item in MemoryKind), default=MemoryKind.EPISODIC.value)
    remember.add_argument(
        "--sensitivity",
        choices=tuple(item.value for item in DataClassification),
        default=DataClassification.LOCAL_ONLY.value,
    )
    remember.add_argument("--confidence", type=float, default=0.7)
    recall = sub.add_parser("recall")
    recall.add_argument("query")
    recall.add_argument("--limit", type=int, default=5)
    correct = sub.add_parser("correct")
    correct.add_argument("memory_id")
    correct.add_argument("content")
    forget = sub.add_parser("forget")
    forget.add_argument("memory_id")
    memories = sub.add_parser("memories")
    memories.add_argument("--limit", type=int, default=50)
    export = sub.add_parser("memory-export")
    export.add_argument("--path")

    backup = sub.add_parser("backup")
    backup_sub = backup.add_subparsers(dest="backup_command", required=True)
    create = backup_sub.add_parser("create")
    create.add_argument("--destination")
    verify = backup_sub.add_parser("verify")
    verify.add_argument("backup_dir")
    restore = backup_sub.add_parser("restore")
    restore.add_argument("backup_dir")
    restore.add_argument("--yes", action="store_true")

    retention = sub.add_parser("retention")
    retention.add_argument("--apply", action="store_true")
    retention.add_argument("--yes", action="store_true")
    for name, default in (
        ("episodic-days", 30),
        ("operational-days", 90),
        ("tombstone-days", 30),
        ("task-days", 90),
        ("journal-days", 90),
        ("checkpoint-days", 90),
    ):
        retention.add_argument(f"--{name}", type=int, default=default)
    return parser


def run_demo(alex: Orchestrator) -> int:
    demo_dir = alex.workspace_root / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    path = "demo/estado.txt"

    created = alex.submit(Action(ActionKind.CREATE_FILE, "Crear borrador", {"path": path, "content": "uno\n"}))
    print("1. Crear archivo nuevo:")
    print_task(created)

    overwrite = alex.submit(Action(ActionKind.OVERWRITE_FILE, "Modificar archivo", {"path": path, "content": "dos\n"}))
    print("2. Modificar exige aprobación:")
    print_task(overwrite)

    approved = alex.decide(overwrite.id, "once")
    print("3. Aprobar una vez y verificar:")
    print_task(approved)

    second = alex.submit(Action(ActionKind.OVERWRITE_FILE, "Segunda modificación", {"path": path, "content": "tres\n"}))
    print("4. Una segunda modificación vuelve a pedir permiso:")
    print_task(second)

    rejected = alex.decide(second.id, "reject")
    print("5. Rechazo sin cambiar el archivo:")
    print_task(rejected)

    final_text = (demo_dir / "estado.txt").read_text(encoding="utf-8")
    expected = created.state == TaskState.SUCCEEDED
    expected &= overwrite.state == TaskState.AWAITING_APPROVAL
    expected &= approved.state == TaskState.SUCCEEDED
    expected &= second.state == TaskState.AWAITING_APPROVAL
    expected &= rejected.state == TaskState.BLOCKED
    expected &= final_text == "dos\n"
    print(f"Contenido final verificado: {final_text!r}")
    return 0 if expected else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    workspace = Path(args.workspace).resolve()
    if args.command == "backup" and args.backup_command == "restore":
        if not args.yes:
            print(json.dumps({"error": "Restaurar requiere --yes y no puede ejecutarse con ALEX abierto."}))
            return 2
        try:
            report = BackupService(workspace / ".alex").restore_backup(args.backup_dir, overwrite=True)
            print(json.dumps({"status": "restored", "restored_to": report.restored_to, "previous_data": report.previous_data}, ensure_ascii=False, indent=2))
            return 0
        except (ValueError, OSError) as error:
            print(json.dumps({"error": str(error)}, ensure_ascii=False))
            return 1
    alex = Orchestrator(workspace)
    try:
        if args.command in {"create", "overwrite"}:
            kind = ActionKind.CREATE_FILE if args.command == "create" else ActionKind.OVERWRITE_FILE
            task = alex.submit(Action(kind, f"{args.command} local", {"path": args.path, "content": args.content}))
            print_task(task)
            return 0 if task.state in {TaskState.SUCCEEDED, TaskState.AWAITING_APPROVAL} else 1
        if args.command in {"approve", "reject"}:
            result = ConversationService(ModelRouter.offline(), alex).decide(
                args.task_id,
                "once" if args.command == "approve" else "reject",
            )
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0 if result.status in {ConversationStatus.COMPLETED, ConversationStatus.BLOCKED} else 1
        if args.command == "run":
            task = alex.submit(
                Action(
                    ActionKind.RUN_COMMAND,
                    "comando del catálogo",
                    {"tool_id": args.tool_id, "args": args.args, "cwd": args.cwd},
                )
            )
            print_task(task)
            return 0 if task.state == TaskState.SUCCEEDED else 1
        if args.command == "tools":
            for definition in alex.commands.catalog.list():
                print(f"{definition.tool_id}\t{definition.executable}")
            return 0
        if args.command in {"ai-status", "propose", "act"}:
            try:
                router = router_from_args(args)
            except ValueError as error:
                print(json.dumps({"active": False, "error": str(error)}, ensure_ascii=False))
                return 2
        if args.command == "act":
            result = ConversationService(router, alex).act(
                args.intention,
                data_classification=DataClassification(args.classification),
                use_memory=args.use_memory,
            )
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0 if result.status in {ConversationStatus.COMPLETED, ConversationStatus.AWAITING_APPROVAL} else 1
        if args.command == "ai-status":
            if router.provider is None:
                print(json.dumps({"active": False, "status": "offline", "message": "Síntesis por IA no activa."}, ensure_ascii=False))
            else:
                available = router.provider.is_available()
                print(json.dumps({
                    "active": available,
                    "status": "available" if available else "unavailable",
                    "provider": router.provider.provider_id,
                    "destination": router.provider.destination,
                    "model": router.provider.model,
                }, ensure_ascii=False))
            return 0
        if args.command == "propose":
            result = CoordinatorRole(router).propose(
                args.intention,
                data_classification=DataClassification(args.classification),
            )
            payload = {
                "active": result.active,
                "error": result.error,
                "response": result.response.to_public_dict() if result.response else None,
                "proposal": Task(action=result.action).to_dict()["action"] if result.action else None,
                "executed": False,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0 if result.active else 1
        if args.command == "remember":
            result = MemoryService(alex.memory).remember(
                args.content,
                kind=MemoryKind(args.kind),
                sensitivity=DataClassification(args.sensitivity),
                confidence=args.confidence,
            )
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "recall":
            result = MemoryService(alex.memory).recall(args.query, limit=args.limit)
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "correct":
            result = MemoryService(alex.memory).correct(args.memory_id, args.content)
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "forget":
            result = MemoryService(alex.memory).forget(args.memory_id)
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0 if result.status == "deleted" else 1
        if args.command == "memories":
            result = MemoryService(alex.memory).list(limit=args.limit)
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "memory-export":
            result = MemoryService(alex.memory).export(args.path)
            print(json.dumps(result.to_public_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "backup" and args.backup_command == "create":
            destination = BackupService(alex.data_dir).create_backup(args.destination)
            verification = BackupService.verify_backup(destination)
            print(json.dumps({"status": "created", "backup_dir": str(destination), "valid": verification.valid}, ensure_ascii=False, indent=2))
            return 0 if verification.valid else 1
        if args.command == "backup" and args.backup_command == "verify":
            verification = BackupService.verify_backup(args.backup_dir)
            print(json.dumps({"valid": verification.valid, "errors": verification.errors}, ensure_ascii=False, indent=2))
            return 0 if verification.valid else 1
        if args.command == "retention":
            if args.apply and not args.yes:
                print(json.dumps({"error": "Aplicar retención requiere --yes; sin --apply solo se muestra preview."}))
                return 2
            policy = RetentionPolicy(
                enabled=True,
                episodic_days=args.episodic_days,
                operational_days=args.operational_days,
                tombstone_days=args.tombstone_days,
                task_days=args.task_days,
                journal_days=args.journal_days,
                checkpoint_days=args.checkpoint_days,
            )
            report = RetentionService(
                alex.memory,
                alex.store,
                alex.journal,
                alex.data_dir,
            ).apply(policy, dry_run=not args.apply)
            print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "stop":
            alex.stop()
            print("ALEX detenido: nuevas acciones bloqueadas.")
            return 0
        if args.command == "resume":
            alex.resume()
            print("ALEX reanudado por el usuario.")
            return 0
        if args.command == "demo":
            return run_demo(alex)
        return 2
    except (ValueError, KeyError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2
    finally:
        alex.close()


if __name__ == "__main__":
    raise SystemExit(main())
