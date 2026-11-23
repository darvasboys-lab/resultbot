"""Covered-call accumulation strategy, isolated from ResultBot's live signal path.

No import in this package starts a service or submits an order.
"""
from .planner import AccumulationPlan, Batch, PositionInput, build_plan
from .discovery import discover_candidates, Discovery, Candidate

__all__ = ["AccumulationPlan", "Batch", "PositionInput", "build_plan", "discover_candidates", "Discovery", "Candidate"]
