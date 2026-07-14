# -*- coding: utf-8 -*-
"""Phase 5 TDD: Budget tracker."""
import pytest

from xruntime._runtime._models import (
    BudgetExceededError,
    BudgetTracker,
    ModelDescriptor,
    ModelPricing,
    estimate_cost,
)


def _model(
    input_per_1m: float = 3.0,
    output_per_1m: float = 15.0,
    cached_per_1m: float = 0.3,
) -> ModelDescriptor:
    """Build a test model."""
    return ModelDescriptor(
        id="test-model",
        provider="test",
        pricing=ModelPricing(
            input_per_1m=input_per_1m,
            output_per_1m=output_per_1m,
            cached_per_1m=cached_per_1m,
        ),
    )


class TestEstimateCost:
    """Cost estimation."""

    def test_estimated_cost_before_call(self) -> None:
        """estimate_cost should compute input + output + cached."""
        model = _model()
        cost = estimate_cost(model, input_tokens=1000, output_tokens=500)
        # 1000/1M * 3.0 + 500/1M * 15.0 = 0.003 + 0.0075 = 0.0105
        assert cost == pytest.approx(0.0105, rel=1e-3)

    def test_cached_tokens_priced_separately(self) -> None:
        """Cached tokens should use the cached rate."""
        model = _model()
        cost = estimate_cost(
            model,
            input_tokens=0,
            output_tokens=0,
            cached_tokens=1000,
        )
        # 1000/1M * 0.3 = 0.0003
        assert cost == pytest.approx(0.0003, rel=1e-3)


class TestBudgetTracker:
    """Budget tracking."""

    def test_budget_denied_before_model_call(self) -> None:
        """A call exceeding the budget should raise."""
        model = _model(input_per_1m=1000.0)
        tracker = BudgetTracker(budget_usd=0.01)
        with pytest.raises(BudgetExceededError):
            tracker.check(model, input_tokens=1000, output_tokens=0)

    def test_budget_accumulates_across_steps(self) -> None:
        """Cost should accumulate across multiple calls."""
        model = _model()
        tracker = BudgetTracker(budget_usd=1.0)
        tracker.record(model, input_tokens=1000, output_tokens=0)
        tracker.record(model, input_tokens=1000, output_tokens=0)
        # 2 * (1000/1M * 3.0) = 0.006
        assert tracker.accumulated == pytest.approx(0.006, rel=1e-3)

    def test_usage_recorded_after_model_call(self) -> None:
        """record() should return a UsageRecord."""
        model = _model()
        tracker = BudgetTracker()
        record = tracker.record(
            model,
            input_tokens=100,
            output_tokens=50,
            run_id="run-1",
            step_id="step-1",
        )
        assert record.model_id == "test-model"
        assert record.input_tokens == 100
        assert record.output_tokens == 50
        assert record.run_id == "run-1"
        assert record.step_id == "step-1"
        assert record.cost_usd > 0

    def test_budget_exceeded_marks_run_failed(self) -> None:
        """When budget is exceeded, check raises BudgetExceededError."""
        model = _model(input_per_1m=100000.0)
        tracker = BudgetTracker(budget_usd=0.01)
        with pytest.raises(BudgetExceededError) as exc_info:
            tracker.check(model, input_tokens=1000, output_tokens=0)
        assert exc_info.value.estimated_cost > 0
        assert exc_info.value.budget == 0.01

    def test_cost_dashboard_query(self) -> None:
        """tenant_cost_summary should aggregate by model."""
        model = _model()
        tracker = BudgetTracker()
        tracker.record(model, input_tokens=100, output_tokens=0)
        tracker.record(model, input_tokens=200, output_tokens=0)
        summary = tracker.tenant_cost_summary()
        assert "test-model" in summary
        assert summary["test-model"] > 0

    def test_unlimited_budget_allows_all(self) -> None:
        """No budget (None) should allow any cost."""
        model = _model(input_per_1m=1_000_000.0)
        tracker = BudgetTracker(budget_usd=None)
        cost = tracker.check(model, input_tokens=1000, output_tokens=0)
        assert cost > 0
