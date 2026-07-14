# -*- coding: utf-8 -*-
"""Phase 5 TDD: Model catalog."""
import pytest

from xruntime._runtime._models import (
    ModelCatalog,
    ModelDescriptor,
    ModelPricing,
)


class TestModelCatalog:
    """Model catalog registration and lookup."""

    def test_model_catalog_register(self) -> None:
        """A registered model should be retrievable."""
        catalog = ModelCatalog()
        model = ModelDescriptor(
            id="claude-sonnet-4",
            provider="anthropic",
            pricing=ModelPricing(
                input_per_1m=3.0,
                output_per_1m=15.0,
            ),
        )
        catalog.register(model)
        fetched = catalog.get("claude-sonnet-4")
        assert fetched is not None
        assert fetched.provider == "anthropic"

    def test_model_catalog_duplicate_version(self) -> None:
        """Registering the same id+version twice should fail."""
        catalog = ModelCatalog()
        model = ModelDescriptor(id="m1", provider="p1", version="1.0")
        catalog.register(model)
        with pytest.raises(ValueError, match="already registered"):
            catalog.register(
                ModelDescriptor(id="m1", provider="p1", version="1.0"),
            )

    def test_model_descriptor_requires_pricing(self) -> None:
        """A descriptor without pricing defaults to zero."""
        model = ModelDescriptor(id="m1", provider="p1")
        assert model.pricing.input_per_1m == 0.0
        assert model.pricing.output_per_1m == 0.0

    def test_model_descriptor_compliance_tags(self) -> None:
        """Compliance tags should be stored."""
        model = ModelDescriptor(
            id="m1",
            provider="p1",
            compliance_tags=["soc2", "gdpr"],
        )
        assert "soc2" in model.compliance_tags
        assert "gdpr" in model.compliance_tags

    def test_model_catalog_disabled_model_not_selectable(self) -> None:
        """Disabled models should not appear in list_active."""
        catalog = ModelCatalog()
        active = ModelDescriptor(id="m1", provider="p1", status="active")
        disabled = ModelDescriptor(id="m2", provider="p1", status="disabled")
        catalog.register(active)
        catalog.register(disabled)
        actives = catalog.list_active()
        assert active in actives
        assert disabled not in actives

    def test_model_capabilities(self) -> None:
        """Capability flags should reflect capabilities list."""
        model = ModelDescriptor(
            id="m1",
            provider="p1",
            capabilities=["tools", "vision", "streaming"],
        )
        assert model.supports_tools is True
        assert model.supports_vision is True
