from __future__ import annotations

import subprocess
import sys
import time
import unittest

from alex_jarvis.metrics import (
    BenchmarkBudget,
    BenchmarkStatus,
    RSSSampler,
    RunMetrics,
    StabilityStatus,
    evaluate_benchmark,
    measure_operation,
)


class MetricsTests(unittest.TestCase):
    def complete(self) -> RunMetrics:
        return RunMetrics(
            "modelo",
            "local",
            total_ms=1000,
            ttft_ms=100,
            tokens=20,
            tokens_per_second=10,
            peak_rss_bytes=2 * 1024**3,
            stability=StabilityStatus.STABLE,
            stability_seconds=600,
        )

    def test_smoke_never_verifies_without_stability(self) -> None:
        metrics = RunMetrics(
            "modelo",
            "local",
            total_ms=1000,
            ttft_ms=100,
            tokens=20,
            tokens_per_second=10,
            peak_rss_bytes=100,
        )
        verdict = evaluate_benchmark(metrics)
        self.assertEqual(verdict.status, BenchmarkStatus.NOT_VERIFIED)
        self.assertIn("estabilidad no evaluada", verdict.reasons)

    def test_complete_metrics_can_verify(self) -> None:
        self.assertEqual(evaluate_benchmark(self.complete()).status, BenchmarkStatus.VERIFIED)

    def test_budgets_fail_with_reasons(self) -> None:
        value = self.complete()
        value = RunMetrics(
            value.model,
            value.provider,
            value.total_ms,
            ttft_ms=40_000,
            tokens=value.tokens,
            tokens_per_second=0.2,
            peak_rss_bytes=8 * 1024**3,
            stability=value.stability,
            stability_seconds=1,
        )
        verdict = evaluate_benchmark(value, BenchmarkBudget())
        self.assertEqual(verdict.status, BenchmarkStatus.NOT_VERIFIED)
        self.assertGreaterEqual(len(verdict.reasons), 4)

    def test_missing_measurement_is_not_assessed(self) -> None:
        self.assertEqual(evaluate_benchmark(None).status, BenchmarkStatus.NOT_ASSESSED)

    def test_serialization_has_no_secret_fields(self) -> None:
        payload = self.complete().to_dict()
        self.assertEqual(payload["stability"], "stable")
        self.assertNotIn("prompt", payload)
        self.assertNotIn("api_key", payload)

    def test_rss_sampler_reads_real_process(self) -> None:
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"])
        sampler = RSSSampler(process.pid, interval_seconds=0.05)
        sampler.start()
        process.wait(timeout=3)
        peak = sampler.stop()
        self.assertIsNotNone(peak)
        self.assertGreater(peak, 0)

    def test_measure_operation_keeps_stability_unassessed(self) -> None:
        metrics = measure_operation(
            model="modelo",
            provider="local",
            operation=lambda: (time.sleep(0.03), {"ttft_ms": 5, "tokens": 2, "tokens_per_second": 4.0})[1],
        )
        self.assertGreater(metrics.total_ms, 0)
        self.assertEqual(metrics.stability, StabilityStatus.NOT_ASSESSED)
        self.assertEqual(evaluate_benchmark(metrics).status, BenchmarkStatus.NOT_VERIFIED)


if __name__ == "__main__":
    unittest.main()
