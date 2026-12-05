"""Primitive 2: Timers — separate table from the Inbox.

- follow_up: one-shot, fires once at fire_at.
- schedule: recurring, via cron_expr (5-field) or interval_seconds.
When due, a timer injects an Event into the Inbox (source="timer",
source_id=f"timer:{id}:{fire-slot}" for dedup) — it never runs the agent itself.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from croniter import croniter

from ..models import Timer, utcnow
from . import inbox as inbox_mod


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_next(timer: Timer, base: datetime | None = None) -> datetime | None:
    base = _ensure_aware(base) or utcnow()
    if timer.kind == "follow_up":
        return _ensure_aware(timer.fire_at)
    if timer.cron_expr:
        return croniter(timer.cron_expr, base).get_next(datetime)
    if timer.interval_seconds:
        return base + timedelta(seconds=timer.interval_seconds)
    return _ensure_aware(timer.fire_at)


def create_timer(db, **kwargs) -> Timer:
    t = Timer(**kwargs)
    t.next_fire_at = compute_next(t, base=utcnow() - timedelta(seconds=1) if t.kind == "schedule" and t.cron_expr else None)
    if t.kind == "follow_up":
        t.next_fire_at = _ensure_aware(t.fire_at)
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


def fire_due_timers(db, *, now: datetime | None = None) -> list[str]:
    """Fire all due timers. Returns the event ids created."""
    now = _ensure_aware(now) or utcnow()
    from sqlalchemy import select

    timers = db.scalars(
        select(Timer).where(Timer.status == "active", Timer.next_fire_at.is_not(None), Timer.next_fire_at <= now)
    ).all()
    created: list[str] = []
    for t in timers:
        slot = (t.next_fire_at or now).isoformat()
        try:
            ev = inbox_mod.enqueue(
                db,
                inbox_name=t.inbox_name,
                source="timer",
                source_id=f"timer:{t.id}:{slot}",
                type=t.event_type,
                payload={**(t.event_payload or {}), "_timer_id": t.id, "_timer_kind": t.kind},
            )
            created.append(ev.id)
        except inbox_mod.DuplicateEvent as dup:
            created.append(dup.existing.id)
        t.last_fired_at = now
        if t.kind == "follow_up":
            t.status = "done"
            t.next_fire_at = None
        else:
            t.next_fire_at = compute_next(t, base=now)
        db.commit()
    return created
