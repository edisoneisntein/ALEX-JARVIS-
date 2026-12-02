"""Catálogo cerrado V1: comandos de lectura, sin red y con sandbox."""

from __future__ import annotations

import platform
from collections.abc import Iterable
from pathlib import Path

from .contracts import CommandDefinition


class CommandCatalog:
    def __init__(self, definitions: Iterable[CommandDefinition]) -> None:
        self._definitions: dict[str, CommandDefinition] = {}
        for definition in definitions:
            if definition.tool_id in self._definitions:
                raise ValueError(f"Herramienta duplicada: {definition.tool_id}")
            self._definitions[definition.tool_id] = definition

    def get(self, tool_id: str) -> CommandDefinition:
        try:
            return self._definitions[tool_id]
        except KeyError as error:
            raise ValueError(f"Herramienta no autorizada: {tool_id}") from error

    def list(self) -> list[CommandDefinition]:
        return [self._definitions[key] for key in sorted(self._definitions)]


def _git_executable() -> str:
    candidates = (
        ("/usr/local/bin/git", "/usr/bin/git")
        if platform.system() == "Darwin"
        else ("/usr/bin/git", "/usr/local/bin/git")
    )
    for candidate in candidates:
        path = Path(candidate)
        if path.is_symlink():
            path = path.resolve()
        if path.is_file():
            return str(path)
    return "/usr/bin/git"


def default_catalog() -> CommandCatalog:
    git = _git_executable()
    return CommandCatalog(
        [
            CommandDefinition("system.uname", "/usr/bin/uname", ("-a",)),
            CommandDefinition("system.sw_vers", "/usr/bin/sw_vers"),
            CommandDefinition(
                "git.status",
                git,
                ("status", "--short", "--branch"),
            ),
            CommandDefinition(
                "git.diff",
                git,
                ("diff", "--"),
                allow_paths=True,
                max_path_args=10,
            ),
        ]
    )
