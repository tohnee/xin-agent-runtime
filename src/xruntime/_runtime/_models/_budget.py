# -*- coding: utf-8 -*-
"""Budget tracker - pre-flight cost check and accumulation.

Estimates cost before a model call, rejects calls that exceed the
budget, and accumulates actual usage across steps.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ._catalog import ModelDescriptor, ModelPricing


@dataclass
class UsageRecord:
    """A single model usage event.

    Args:
        model_id (`str`): The model used.
        provider (`str`): The provider.
        input_tokens (`int`): Input tokens consumed.
        output_tokens (`int`): Output tokens generated.
        cached_tokens (`int`): Cached input tokens.
        cost_usd (`float`): Estimated cost in USD.
        run_id (`str | None`): The run id.
        step_id (`str | None`): The step id.
    """

    model_id: str
    provider: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    cost_usd: float = 0.0
    run_id: str | None = None
    step_id: str | None = None


def estimate_cost(
    model: ModelDescriptor,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
) -> float:
    """Estimate the cost of a model call.

    Args:
        model (`ModelDescriptor`): The model.
        input_tokens (`int`): Input tokens.
        output_tokens (`int`): Output tokens.
        cached_tokens (`int`): Cached input tokens.

    Returns:
        `float`: Estimated cost in USD.
    """
    p = model.pricing
    cost = (
        (input_tokens / 1_000_000) * p.input_per_1m
        + (output_tokens / 1_000_000) * p.output_per_1m
        + (cached_tokens / 1_000_000) * p.cached_per_1m
    )
    return round(cost, 6)


class BudgetExceededError(Exception):
    """Raised when a budget is exceeded."""

    def __init__(self, message: str, estimated_cost: float, budget: float) -> None:
        """Initialize the error.

        Args:
            message (`str`): Error message.
            estimated_cost (`float`): The estimated cost.
            budget (`float`): The budget limit.
        """
        super().__init__(message)
        self.estimated_cost = estimated_cost
        self.budget = budget


class BudgetTracker:
    """Track accumulated cost against a budget.

    Args:
        budget_usd (`float | None`): Maximum budget in USD. None
            means unlimited.
    """

    def __init__(self, budget_usd: float | None = None) -> None:
        """Initialize the tracker."""
        self._budget = budget_usd
        self._accumulated: float = 0.0
        self._usage: list[UsageRecord] = []

    @property
    def budget(self) -> float | None:
        """`float | None`: The budget limit."""
        return self._budget

    @property
    def accumulated(self) -> float:
        """`float`: Accumulated cost so far."""
        return self._accumulated

    @property
    def remaining(self) -> float:
        """`float`: Remaining budget (infinity if unlimited)."""
        if self._budget is None:
            return float("inf")
        return max(0.0, self._budget - self._accumulated)

    def check(
        self,
        model: ModelDescriptor,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
    ) -> float:
        """Pre-flight check: estimate cost and reject if over budget.

        Args:
            model (`ModelDescriptor`): The model.
            input_tokens (`int`): Estimated input tokens.
            output_tokens (`int`): Estimated output tokens.
            cached_tokens (`int`): Estimated cached tokens.

        Returns:
            `float`: The estimated cost.

        Raises:
            `BudgetExceededError`: If the estimated cost exceeds the
                remaining budget.
        """
        cost = estimate_cost(model, input_tokens, output_tokens, cached_tokens)
        if self._budget is not None:
            if self._accumulated + cost > self._budget:
                raise BudgetExceededError(
                    f"estimated cost ${cost:.6f} + accumulated "
                    f"${self._accumulated:.6f} exceeds budget "
                    f"${self._budget:.6f}",
                    estimated_cost=cost,
                    budget=self._budget,
                )
        return cost

    def record(
        self,
        model: ModelDescriptor,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
        run_id: str | None = None,
        step_id: str | None = None,
    ) -> UsageRecord:
        """Record actual usage and accumulate cost.

        Args:
            model (`ModelDescriptor`): The model used.
            input_tokens (`int`): Actual input tokens.
            output_tokens (`int`): Actual output tokens.
            cached_tokens (`int`): Actual cached tokens.
            run_id (`str | None`): The run id.
            step_id (`str | None`): The step id.

        Returns:
            `UsageRecord`: The recorded usage.
        """
        cost = estimate_cost(
            model,
            input_tokens,
            output_tokens,
            cached_tokens,
        )
        record = UsageRecord(
            model_id=model.id,
            provider=model.provider,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            cost_usd=cost,
            run_id=run_id,
            step_id=step_id,
        )
        self._usage.append(record)
        self._accumulated = round(self._accumulated + cost, 6)
        return record

    def list_usage(self) -> list[UsageRecord]:
        """List all usage records.

        Returns:
            `list[UsageRecord]`: All recorded usage.
        """
        return list(self._usage)

    def tenant_cost_summary(
        self,
        records: list[UsageRecord] | None = None,
    ) -> dict[str, float]:
        """Summarize cost by model.

        Args:
            records (`list[UsageRecord] | None`): Records to
                summarize. Defaults to this tracker's records.

        Returns:
            `dict[str, float]`: model_id -> total cost.
        """
        records = records or self._usage
        summary: dict[str, float] = {}
        for r in records:
            summary[r.model_id] = round(
                summary.get(r.model_id, 0.0) + r.cost_usd,
                6,
            )
        return summary
