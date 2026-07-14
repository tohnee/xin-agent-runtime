# -*- coding: utf-8 -*-
"""Phase 8 TDD: Telemetry context and metrics."""
import pytest

from xruntime._runtime._telemetry import (
    Counter,
    Histogram,
    MetricsCollector,
    TelemetryContext,
    get_telemetry_context,
    reset_telemetry_context,
    set_telemetry_context,
    with_telemetry,
)


class TestTelemetryContext:
    """Telemetry context propagation."""

    def test_context_defaults(self) -> None:
        """A fresh context should have empty fields."""
        ctx = TelemetryContext()
        assert ctx.trace_id == ""
        assert ctx.tenant_id == ""
        assert ctx.run_id == ""

    def test_context_to_dict_omits_empty(self) -> None:
        """to_dict should omit empty fields."""
        ctx = TelemetryContext(trace_id="t1", tenant_id="t1")
        d = ctx.to_dict()
        assert "trace_id" in d
        assert "tenant_id" in d
        assert "run_id" not in d

    @pytest.mark.asyncio
    async def test_with_telemetry_sets_and_resets(self) -> None:
        """with_telemetry should set fields for the async context."""
        token = with_telemetry(trace_id="trace-1", run_id="run-1")
        ctx = get_telemetry_context()
        assert ctx.trace_id == "trace-1"
        assert ctx.run_id == "run-1"
        reset_telemetry_context(token)
        ctx = get_telemetry_context()
        assert ctx.trace_id == ""

    @pytest.mark.asyncio
    async def test_context_isolated_per_task(self) -> None:
        """Each async task should have its own telemetry context."""
        import asyncio

        async def _task(trace_id: str) -> str:
            with_telemetry(trace_id=trace_id)
            await asyncio.sleep(0.01)
            return get_telemetry_context().trace_id

        results = await asyncio.gather(
            _task("trace-a"),
            _task("trace-b"),
        )
        assert set(results) == {"trace-a", "trace-b"}


class TestMetrics:
    """Metrics collection."""

    def test_counter_increment(self) -> None:
        """Counter.inc should increase the value."""
        c = Counter("test_total", "test", ("status",))
        c.inc(status="ok")
        c.inc(status="ok")
        c.inc(status="error")
        lines = c.export()
        assert any("test_total" in l and "2" in l for l in lines)
        assert any("test_total" in l and "1" in l for l in lines)

    def test_histogram_observe(self) -> None:
        """Histogram.observe should update sum and count."""
        h = Histogram("test_seconds", "test")
        h.observe(0.5)
        h.observe(1.5)
        lines = h.export()
        assert any("test_seconds_sum 2.0" in l for l in lines)
        assert any("test_seconds_count 2" in l for l in lines)

    def test_metrics_collector_export(self) -> None:
        """MetricsCollector should export all enterprise metrics."""
        collector = MetricsCollector()
        collector.requests.inc(protocol="anthropic", status="200")
        collector.runs.inc(protocol="anthropic", status="succeeded")
        collector.model_calls.inc(model_id="claude", provider="anthropic")
        text = collector.export_prometheus()
        assert "xruntime_requests_total" in text
        assert "xruntime_runs_total" in text
        assert "xruntime_model_calls_total" in text
        assert "xruntime_run_duration_seconds" in text
        assert "xruntime_policy_denies_total" in text
        assert "xruntime_sandbox_starts_total" in text

    def test_metrics_collector_has_all_required_metrics(self) -> None:
        """All metrics from the plan should be registered."""
        collector = MetricsCollector()
        text = collector.export_prometheus()
        required = [
            "xruntime_requests_total",
            "xruntime_request_duration_seconds",
            "xruntime_runs_total",
            "xruntime_run_duration_seconds",
            "xruntime_active_runs",
            "xruntime_run_failures_total",
            "xruntime_model_calls_total",
            "xruntime_model_latency_seconds",
            "xruntime_model_tokens_total",
            "xruntime_model_cost_usd_total",
            "xruntime_tool_calls_total",
            "xruntime_tool_latency_seconds",
            "xruntime_policy_denies_total",
            "xruntime_sandbox_starts_total",
            "xruntime_sandbox_failures_total",
            "xruntime_retrieval_latency_seconds",
            "xruntime_queue_depth",
        ]
        for metric in required:
            assert metric in text, f"missing metric: {metric}"
