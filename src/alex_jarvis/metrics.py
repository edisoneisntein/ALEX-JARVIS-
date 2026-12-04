"""Métricas de modelos y verificación condicionada a evidencia completa."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class StabilityStatus(str, Enum):
    STABLE = "stable"
    DEGRADED = "degraded"
    NOT_ASSESSED = "not_assessed"


class BenchmarkStatus(str, Enum):
    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    NOT_ASSESSED = "not_assessed"


@dataclass(frozen=True, slots=True)
class RunMetrics:
    model: str
    provider: str
    total_ms: int
    ttft_ms: int | None = None
    tokens: int | None = None
    tokens_per_second: float | None = None
    peak_rss_bytes: int | None = None
    stability: StabilityStatus = StabilityStatus.NOT_ASSESSED
    stability_seconds: float = 0.0
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "provider": self.provider,
            "total_ms": self.total_ms,
            "ttft_ms": self.ttft_ms,
            "tokens": self.tokens,
            "tokens_per_second": self.tokens_per_second,
            "peak_rss_bytes": self.peak_rss_bytes,
            "stability": self.stability.value,
            "stability_seconds": self.stability_seconds,
            "notes": list(self.notes),
        }


@dataclass(frozen=True, slots=True)
class BenchmarkBudget:
    max_rss_bytes: int = 4 * 1024**3
    max_ttft_ms: int = 30_000
    min_tokens_per_second: float = 1.0
    min_stability_seconds: float = 300.0


@dataclass(frozen=True, slots=True)
class BenchmarkVerdict:
    status: BenchmarkStatus
    reasons: tuple[str, ...] = field(default_factory=tuple)


class RSSSampler:
    """Muestrea RSS de un PID con ps; no estima ni rellena valores ausentes."""

    def __init__(self, pid: int, interval_seconds: float = 0.1) -> None:
        if isinstance(pid, bool) or pid <= 0:
            raise ValueError("PID no válido.")
        if interval_seconds < 0.02:
            raise ValueError("El intervalo mínimo es 0.02 segundos.")
        self.pid = pid
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._peak: int | None = None

    @staticmethod
    def _ps() -> str:
        for candidate in (Path("/bin/ps"), Path("/usr/bin/ps")):
            if candidate.is_file():
                return str(candidate)
        raise RuntimeError("ps no está disponible para medir RSS.")

    def sample(self) -> int | None:
        try:
            result = subprocess.run(
                [self._ps(), "-p", str(self.pid), "-o", "rss="],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0 or not result.stdout.strip():
            return None
        try:
            kib = int(result.stdout.strip())
        except ValueError:
            return None
        rss = kib * 1024
        self._peak = rss if self._peak is None else max(self._peak, rss)
        return rss

    @property
    def peak_rss_bytes(self) -> int | None:
        return self._peak

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("El sampler ya fue iniciado.")
        self.sample()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            if self.sample() is None:
                break

    def stop(self) -> int | None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.sample()
        return self._peak


def measure_operation(
    *,
    model: str,
    provider: str,
    operation: Callable[[], Mapping[str, Any]],
    inference_pid: int | None = None,
) -> RunMetrics:
    """Mide una operación; la estabilidad prolongada queda siempre sin evaluar."""
    sampler = RSSSampler(inference_pid) if inference_pid is not None else None
    if sampler is not None:
        sampler.start()
    started = time.monotonic()
    try:
        values = dict(operation())
    finally:
        total_ms = int((time.monotonic() - started) * 1000)
        peak = sampler.stop() if sampler is not None else None
    return RunMetrics(
        model=model,
        provider=provider,
        total_ms=total_ms,
        ttft_ms=values.get("ttft_ms"),
        tokens=values.get("tokens"),
        tokens_per_second=values.get("tokens_per_second"),
        peak_rss_bytes=peak,
        notes=("Smoke de protocolo; estabilidad no evaluada.",),
    )


def evaluate_benchmark(
    metrics: RunMetrics | None,
    budget: BenchmarkBudget = BenchmarkBudget(),
) -> BenchmarkVerdict:
    if metrics is None:
        return BenchmarkVerdict(BenchmarkStatus.NOT_ASSESSED, ("No hay medición disponible.",))
    missing = []
    if metrics.peak_rss_bytes is None:
        missing.append("pico RSS no medido")
    if metrics.ttft_ms is None:
        missing.append("TTFT no medido")
    if metrics.tokens_per_second is None:
        missing.append("tokens/s no medidos")
    if metrics.total_ms <= 0:
        missing.append("duración no medida")
    if metrics.stability == StabilityStatus.NOT_ASSESSED:
        missing.append("estabilidad no evaluada")
    if missing:
        return BenchmarkVerdict(BenchmarkStatus.NOT_VERIFIED, tuple(missing))

    failures = []
    if metrics.peak_rss_bytes > budget.max_rss_bytes:
        failures.append("RSS supera el presupuesto")
    if metrics.ttft_ms > budget.max_ttft_ms:
        failures.append("TTFT supera el presupuesto")
    if metrics.tokens_per_second < budget.min_tokens_per_second:
        failures.append("tokens/s por debajo del presupuesto")
    if metrics.stability != StabilityStatus.STABLE:
        failures.append("el sistema no permaneció estable")
    if metrics.stability_seconds < budget.min_stability_seconds:
        failures.append("observación de estabilidad insuficiente")
    return BenchmarkVerdict(
        BenchmarkStatus.NOT_VERIFIED if failures else BenchmarkStatus.VERIFIED,
        tuple(failures),
    )
