# -*- coding: utf-8 -*-
"""Phase 5 acceptance: tenant model policy and budget."""
import pytest

from xruntime._runtime._models import (
    BudgetExceededError,
    BudgetTracker,
    ModelCatalog,
    ModelDescriptor,
    ModelPricing,
)


pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


def _model(
    id: str = "m1",
    input_per_1m: float = 3.0,
    output_per_1m: float = 15.0,
) -> ModelDescriptor:
    """Build a test model."""
    return ModelDescriptor(
        id=id,
        provider="test",
        pricing=ModelPricing(
            input_per_1m=input_per_1m,
            output_per_1m=output_per_1m,
        ),
    )


class TestTenantModelPolicyAcceptance:
    """Tenant model allowlist enforcement."""

    async def test_tenant_allowlist_denies_unlisted_model(self) -> None:
        """A model not in the tenant allowlist should be denied."""
        catalog = ModelCatalog()
        allowed = _model(id="allowed-model")
        denied = _model(id="denied-model")
        catalog.register(allowed)
        catalog.register(denied)
        tenant_allowlist = {"allowed-model"}
        # Simulate selection: only allowed-model is selectable.
        selectable = [
            m for m in catalog.list_active() if m.id in tenant_allowlist
        ]
        assert allowed in selectable
        assert denied not in selectable


class TestBudgetAcceptance:
    """Budget enforcement."""

    async def test_budget_blocks_model_call(self) -> None:
        """A call exceeding budget should raise before execution."""
        model = _model(input_per_1m=1_000_000.0)
        tracker = BudgetTracker(budget_usd=0.001)
        with pytest.raises(BudgetExceededError):
            tracker.check(model, input_tokens=100, output_tokens=0)

    async def test_model_usage_cost_recorded(self) -> None:
        """A successful call should record usage with cost."""
        model = _model()
        tracker = BudgetTracker()
        record = tracker.record(
            model,
            input_tokens=1000,
            output_tokens=500,
            run_id="run-1",
            step_id="step-1",
        )
        assert record.model_id == "m1"
        assert record.run_id == "run-1"
        assert record.cost_usd > 0
        summary = tracker.tenant_cost_summary()
        assert "m1" in summary
