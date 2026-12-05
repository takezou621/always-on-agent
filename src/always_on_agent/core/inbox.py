"""Primitive 1: Event Inbox.

- Events are persisted first, processed later (never process in the HTTP request).
- Deduplication on (source, source_id).
- Claiming is atomic: only one worker claims a given event, and a per-inbox
  guard prevents concurrent runs for the same inbox in one process
  (DB-level claim + FOR UPDATE SKIP LOCKED on PostgreSQL).
"""
from __future__ import annotations

import threading

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..models import Event, utcnow

_inbox_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def inbox_lock(inbox_name: str) -> threading.Lock:
    with _locks_guard:
        return _inbox_locks.setdefault(inbox_name, threading.Lock())


class DuplicateEvent(Exception):
    def __init__(self, existing: Event):
        self.existing = existing
        super().__init__(f"duplicate event source={existing.source} source_id={existing.source_id}")


def enqueue(db, *, inbox_name="default", source="http", source_id=None, type="message", payload=None) -> Event:
    ev = Event(inbox_name=inbox_name, source=source, source_id=source_id, type=type, payload=payload or {})
    db.add(ev)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Event).where(Event.source == source, Event.source_id == source_id)
        )
        raise DuplicateEvent(existing) from None
    db.refresh(ev)
    return ev


def claim_next(db, *, inbox_name: str, worker_id: str) -> Event | None:
    """Atomically claim the oldest pending event for an inbox."""
    q = (
        select(Event)
        .where(Event.inbox_name == inbox_name, Event.status == "pending")
        .order_by(Event.created_at.asc())
    )
    if db.bind and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    ev = db.scalars(q).first()
    if ev is None:
        return None
    ev.status = "processing"
    ev.locked_by = worker_id
    ev.locked_at = utcnow()
    ev.attempts += 1
    db.commit()
    db.refresh(ev)
    return ev


def list_inboxes(db) -> list[str]:
    rows = db.scalars(select(Event.inbox_name).distinct()).all()
    return sorted(set(rows) | {"default"})


def mark_done(db, event: Event) -> None:
    event.status = "done"
    event.processed_at = utcnow()
    event.error = None
    db.commit()


def mark_failed(db, event: Event, error: str, *, max_attempts: int = 3) -> None:
    event.error = error
    event.processed_at = utcnow()
    # Retry by returning to pending until attempts are exhausted.
    event.status = "failed" if event.attempts >= max_attempts else "pending"
    if event.status == "failed":
        event.locked_by = None
    db.commit()
