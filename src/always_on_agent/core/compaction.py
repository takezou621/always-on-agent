"""Phase 2 stub: Session compaction.

Interface is fixed now so Phase 1 code can call it safely (no-op).
Planned behaviour: when a session's context exceeds a token budget,
summarise older runs into Session.context['summary'] and drop raw detail.
"""
from __future__ import annotations


def maybe_compact(db, session, *, token_budget: int = 8000) -> bool:
    return False  # Phase 2
