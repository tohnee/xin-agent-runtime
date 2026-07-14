# -*- coding: utf-8 -*-
"""Model catalog - register models with capabilities, pricing, compliance.

A model catalog entry records everything needed for governance:
provider, region, context size, pricing, retention policy, and
compliance tags. Disabled models are not selectable by the router.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ModelPricing(BaseModel):
    """Pricing for a model.

    Args:
        input_per_1m (`float`): USD per 1M input tokens.
        output_per_1m (`float`): USD per 1M output tokens.
        cached_per_1m (`float`): USD per 1M cached input tokens.
    """

    input_per_1m: float = 0.0
    output_per_1m: float = 0.0
    cached_per_1m: float = 0.0


class ModelDescriptor(BaseModel):
    """A catalog entry for one model.

    Args:
        id (`str`): Unique model id (e.g. ``"claude-sonnet-4"``).
        provider (`str`): Provider name.
        region (`str`): Deployment region.
        context_size (`int`): Max context window in tokens.
        output_size (`int`): Max output tokens.
        capabilities (`list[str]`): ``"tools"``, ``"vision"``,
            ``"streaming"``, ``"reasoning"``.
        pricing (`ModelPricing`): Token pricing.
        retention_policy (`str`): ``"default"``, ``"zero_retention"``.
        compliance_tags (`list[str]`): e.g. ``"soc2"``, ``"gdpr"``.
        status (`str`): ``"active"`` or ``"disabled"``.
        version (`str`): Model version.
    """

    id: str
    provider: str
    region: str = "us"
    context_size: int = 32768
    output_size: int = 8192
    capabilities: list[str] = Field(default_factory=list)
    pricing: ModelPricing = Field(default_factory=ModelPricing)
    retention_policy: str = "default"
    compliance_tags: list[str] = Field(default_factory=list)
    status: str = "active"
    version: str = "1.0"

    @property
    def is_active(self) -> bool:
        """`bool`: True if the model is selectable."""
        return self.status == "active"

    @property
    def supports_tools(self) -> bool:
        """`bool`: True if the model supports tool use."""
        return "tools" in self.capabilities

    @property
    def supports_vision(self) -> bool:
        """`bool`: True if the model supports vision."""
        return "vision" in self.capabilities

    @property
    def is_zero_retention(self) -> bool:
        """`bool`: True if zero-retention policy."""
        return self.retention_policy == "zero_retention"


class ModelCatalog:
    """Registry of model descriptors.

    Args:
        models (`list[ModelDescriptor]`): Pre-registered models.
    """

    def __init__(self, models: list[ModelDescriptor] | None = None) -> None:
        """Initialize the catalog."""
        self._models: dict[str, ModelDescriptor] = {}
        self._versions: dict[str, list[str]] = {}
        for m in (models or []):
            self.register(m)

    def register(self, model: ModelDescriptor) -> None:
        """Register a model.

        Args:
            model (`ModelDescriptor`): The model to register.

        Raises:
            `ValueError`: If a model with the same id and version
                already exists.
        """
        if model.id in self._models:
            if model.version in self._versions.get(model.id, []):
                raise ValueError(
                    f"Model {model.id!r} version {model.version!r} "
                    f"already registered",
                )
        self._models[model.id] = model
        self._versions.setdefault(model.id, []).append(model.version)

    def get(self, model_id: str) -> ModelDescriptor | None:
        """Fetch a model by id.

        Args:
            model_id (`str`): The model id.

        Returns:
            `ModelDescriptor | None`: The model, or None.
        """
        return self._models.get(model_id)

    def list_active(self) -> list[ModelDescriptor]:
        """List all active (selectable) models.

        Returns:
            `list[ModelDescriptor]`: Active models.
        """
        return [m for m in self._models.values() if m.is_active]
