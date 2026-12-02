"""CLI local de demostración y control. No incorpora todavía un modelo de IA."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .contracts import Action, ActionKind, Task, TaskState
from .orchestrator import Orchestrator


def public_task(task: Task) -> dict[str, object]:
    return {
        "id": task.id,
        "state": task.state.value,
        "error": task.error,
        "result": task.result,
    }


def print_task(task: Task) -> None:
    print(json.dumps(public_task(task), ensure_ascii=False, indent=2))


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
    alex = Orchestrator(workspace)
    try:
        if args.command in {"create", "overwrite"}:
            kind = ActionKind.CREATE_FILE if args.command == "create" else ActionKind.OVERWRITE_FILE
            task = alex.submit(Action(kind, f"{args.command} local", {"path": args.path, "content": args.content}))
            print_task(task)
            return 0 if task.state in {TaskState.SUCCEEDED, TaskState.AWAITING_APPROVAL} else 1
        if args.command in {"approve", "reject"}:
            task = alex.decide(args.task_id, "once" if args.command == "approve" else "reject")
            print_task(task)
            return 0 if task.state in {TaskState.SUCCEEDED, TaskState.BLOCKED} else 1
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
    finally:
        alex.close()


if __name__ == "__main__":
    raise SystemExit(main())
