# -*- coding: utf-8 -*-
"""Sandbox-aware risk assessment - re-export for the tools layer.

The canonical :class:`SandboxRiskAssessor` lives in
:mod:`xruntime._runtime._sandbox._risk` (per the Phase 4 plan), but
the tools layer re-exports it here so callers that already import
the tool-level risk primitives can reach both from the same
namespace.
"""
from __future__ import annotations

from xruntime._runtime._sandbox._risk import SandboxRiskAssessor

__all__ = ["SandboxRiskAssessor"]
