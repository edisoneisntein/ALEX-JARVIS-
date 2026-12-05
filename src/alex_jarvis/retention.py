"""Retención explícita y reversible mediante preview antes de aplicar."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .journal import RunJournal
from .memory import MemoryKind, MemoryStore
from .task_store import TaskStore


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    enabled: bool = False
    episodic_days: int = 30
    operational_days: int = 90
    tombstone_days: int = 30
    task_days: int = 90
    journal_days: int = 90
    checkpoint_days: int = 90

    def __post_init__(self) -> None:
        for name in (
            "episodic_days",
            "operational_days",
            "tombstone_days",
            "task_days",
            "journal_days",
            "checkpoint_days",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} debe ser un entero positivo.")


@dataclass(frozen=True, slots=True)
class RetentionReport:
    enabled: bool
    dry_run: bool
    memory_deleted: int = 0
    tombstones_purged: int = 0
    tasks_purged: int = 0
    journal_records_pruned: int = 0
    checkpoints_deleted: int = 0

    def to_dict(self) -> dict[str, int | bool]:
        return {
            "enabled": self.enabled,
            "dry_run": self.dry_run,
            "memory_deleted": self.memory_deleted,
            "tombstones_purged": self.tombstones_purged,
            "tasks_purged": self.tasks_purged,
            "journal_records_pruned": self.journal_records_pruned,
            "checkpoints_deleted": self.checkpoints_deleted,
        }


class RetentionService:
    def __init__(
        self,
        memory: MemoryStore,
        tasks: TaskStore,
        journal: RunJournal,
        data_dir: str | Path,
    ) -> None:
        self.memory = memory
        self.tasks = tasks
        self.journal = journal
        self.data_dir = Path(data_dir)

    @staticmethod
    def _cutoff(days: int) -> str:
        return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    def apply(self, policy: RetentionPolicy, *, dry_run: bool = True) -> RetentionReport:
        if not policy.enabled:
            return RetentionReport(False, dry_run)
        memory_deleted = 0
        for kind, days in (
            (MemoryKind.EPISODIC, policy.episodic_days),
            (MemoryKind.OPERATIONAL, policy.operational_days),
        ):
            memory_deleted += self.memory.purge_expired(kind, self._cutoff(days), dry_run=dry_run)
        tombstones = self.memory.purge_tombstones_before(
            self._cutoff(policy.tombstone_days),
            dry_run=dry_run,
        )
        tasks = self.tasks.purge_terminal_before(self._cutoff(policy.task_days), dry_run=dry_run)
        journal = self.journal.prune_before(self._cutoff(policy.journal_days), dry_run=dry_run)
        checkpoints = self._purge_checkpoints(policy.checkpoint_days, dry_run=dry_run)
        return RetentionReport(
            True,
            dry_run,
            memory_deleted,
            tombstones,
            tasks,
            journal,
            checkpoints,
        )

    def _purge_checkpoints(self, days: int, *, dry_run: bool) -> int:
        root = (self.data_dir / "checkpoints").resolve()
        if not root.is_dir():
            return 0
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        candidates = [
            path for path in root.iterdir()
            if path.is_file() and datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) < cutoff
        ]
        if not dry_run:
            for path in candidates:
                path.unlink()
        return len(candidates)
