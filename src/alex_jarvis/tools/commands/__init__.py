"""Comandos locales controlados, sin shell general."""

from .catalog import CommandCatalog, default_catalog
from .contracts import CommandDefinition, CommandRequest, CommandResult
from .runner import CommandRunner

__all__ = [
    "CommandCatalog",
    "CommandDefinition",
    "CommandRequest",
    "CommandResult",
    "CommandRunner",
    "default_catalog",
]
