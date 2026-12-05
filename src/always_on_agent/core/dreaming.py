"""Phase 2 stub: Dreaming — offline memory consolidation.

Planned behaviour: a scheduled timer event (kind=schedule, type=dreaming)
wakes a run that reviews past sessions/runs, deduplicates Memory entries,
promotes repeated facts from `memo` to `instruction`, and archives stale
progress. No Phase 1 behaviour depends on this module.
"""
from __future__ import annotations


def dream(db, *, namespace: str = "default") -> dict:
    return {"status": "not_implemented_phase2", "namespace": namespace}
