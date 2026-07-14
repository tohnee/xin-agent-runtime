# -*- coding: utf-8 -*-
"""Metrics collector - in-memory counters and histograms for Prometheus.

Exposes a simple counter/histogram registry that can be scraped via
``/metrics`` and exported as Prometheus text format.
"""
from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import Any


class Counter:
    """A monotonically increasing counter.

    Args:
        name (`str`): Metric name.
        help (`str`): Help text.
        labels (`tuple[str, ...]`): Label names.
    """

    def __init__(
        self,
        name: str,
        help: str = "",
        labels: tuple[str, ...] = (),
    ) -> None:
        """Initialize the counter."""
        self.name = name
        self.help = help
        self._labels = labels
        self._values: dict[tuple, float] = defaultdict(float)
        self._lock = Lock()

    def inc(
        self,
        value: float = 1.0,
        **labels: str,
    ) -> None:
        """Increment the counter.

        Args:
            value (`float`): Amount to increment.
            **labels: Label values.
        """
        key = tuple(labels.get(l, "") for l in self._labels)
        with self._lock:
            self._values[key] += value

    def export(self) -> list[str]:
        """Export as Prometheus text lines.

        Returns:
            `list[str]`: Prometheus-format lines.
        """
        lines = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} counter"]
        with self._lock:
            for key, val in self._values.items():
                if self._labels:
                    label_str = ",".join(
                        f'{l}="{v}"' for l, v in zip(self._labels, key)
                    )
                    lines.append(f'{self.name}{{{label_str}}} {val}')
                else:
                    lines.append(f"{self.name} {val}")
        return lines


class Histogram:
    """A simple histogram (sum + count).

    Args:
        name (`str`): Metric name.
        help (`str`): Help text.
    """

    def __init__(self, name: str, help: str = "") -> None:
        """Initialize the histogram."""
        self.name = name
        self.help = help
        self._sum: float = 0.0
        self._count: int = 0
        self._lock = Lock()

    def observe(self, value: float) -> None:
        """Record an observation.

        Args:
            value (`float`): The observed value.
        """
        with self._lock:
            self._sum += value
            self._count += 1

    def export(self) -> list[str]:
        """Export as Prometheus text lines.

        Returns:
            `list[str]`: Prometheus-format lines.
        """
        lines = [
            f"# HELP {self.name} {self.help}",
            f"# TYPE {self.name} histogram",
        ]
        with self._lock:
            lines.append(f'{self.name}_sum {self._sum}')
            lines.append(f'{self.name}_count {self._count}')
        return lines


class MetricsCollector:
    """Registry of metrics.

    Pre-registers the enterprise metrics from the plan:
    - xruntime_requests_total
    - xruntime_request_duration_seconds
    - xruntime_runs_total
    - xruntime_run_duration_seconds
    - xruntime_active_runs
    - xruntime_run_failures_total
    - xruntime_model_calls_total
    - xruntime_model_latency_seconds
    - xruntime_model_tokens_total
    - xruntime_model_cost_usd_total
    - xruntime_tool_calls_total
    - xruntime_tool_latency_seconds
    - xruntime_policy_denies_total
    - xruntime_sandbox_starts_total
    - xruntime_sandbox_failures_total
    - xruntime_retrieval_latency_seconds
    - xruntime_queue_depth
    """

    def __init__(self) -> None:
        """Initialize the collector."""
        self.requests = Counter(
            "xruntime_requests_total",
            "Total requests",
            ("protocol", "status"),
        )
        self.request_duration = Histogram(
            "xruntime_request_duration_seconds",
            "Request duration",
        )
        self.runs = Counter(
            "xruntime_runs_total",
            "Total runs",
            ("protocol", "status"),
        )
        self.run_duration = Histogram(
            "xruntime_run_duration_seconds",
            "Run duration",
        )
        self.active_runs = Counter(
            "xruntime_active_runs",
            "Active runs",
        )
        self.run_failures = Counter(
            "xruntime_run_failures_total",
            "Run failures",
            ("error_code",),
        )
        self.model_calls = Counter(
            "xruntime_model_calls_total",
            "Model calls",
            ("model_id", "provider"),
        )
        self.model_latency = Histogram(
            "xruntime_model_latency_seconds",
            "Model call latency",
        )
        self.model_tokens = Counter(
            "xruntime_model_tokens_total",
            "Model tokens",
            ("model_id", "type"),
        )
        self.model_cost = Counter(
            "xruntime_model_cost_usd_total",
            "Model cost USD",
        )
        self.tool_calls = Counter(
            "xruntime_tool_calls_total",
            "Tool calls",
            ("tool_name", "status"),
        )
        self.tool_latency = Histogram(
            "xruntime_tool_latency_seconds",
            "Tool call latency",
        )
        self.policy_denies = Counter(
            "xruntime_policy_denies_total",
            "Policy denials",
            ("action",),
        )
        self.sandbox_starts = Counter(
            "xruntime_sandbox_starts_total",
            "Sandbox starts",
        )
        self.sandbox_failures = Counter(
            "xruntime_sandbox_failures_total",
            "Sandbox failures",
        )
        self.retrieval_latency = Histogram(
            "xruntime_retrieval_latency_seconds",
            "Retrieval latency",
        )
        self.queue_depth = Counter(
            "xruntime_queue_depth",
            "Queue depth",
        )

    def export_prometheus(self) -> str:
        """Export all metrics as Prometheus text format.

        Returns:
            `str`: Prometheus-format text.
        """
        lines: list[str] = []
        for metric in [
            self.requests,
            self.request_duration,
            self.runs,
            self.run_duration,
            self.active_runs,
            self.run_failures,
            self.model_calls,
            self.model_latency,
            self.model_tokens,
            self.model_cost,
            self.tool_calls,
            self.tool_latency,
            self.policy_denies,
            self.sandbox_starts,
            self.sandbox_failures,
            self.retrieval_latency,
            self.queue_depth,
        ]:
            lines.extend(metric.export())
        return "\n".join(lines) + "\n"
