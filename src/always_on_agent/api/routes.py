from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from ..core import inbox as inbox_mod
from ..core import memory as memory_mod
from ..core import outbox as outbox_mod
from ..core import permissions as perm_mod
from ..core import timers as timers_mod
from ..core import worker as worker_mod
from ..db import get_db
from ..models import Event, MemoryEntry, OutboxMessage, PermissionRequest, Run, Session, Timer, utcnow
from ..schemas import DecideIn, EventIn, EventOut, MemoryIn, MemoryOut, OutboxIn, OutboxOut, PermissionModeIn, TimerIn, TimerOut

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok", "service": "always-on-agent"}


# --- Event Inbox ---
@router.post("/inbox/events", response_model=EventOut, status_code=201)
def post_event(body: EventIn, db: DBSession = Depends(get_db)):
    try:
        ev = inbox_mod.enqueue(db, inbox_name=body.inbox_name, source=body.source, source_id=body.source_id, type=body.type, payload=body.payload)
    except inbox_mod.DuplicateEvent as dup:
        return dup.existing  # idempotent: duplicate delivery returns the original
    return ev


@router.get("/inbox/events", response_model=list[EventOut])
def list_events(inbox_name: str = "default", status: str | None = None, db: DBSession = Depends(get_db)):
    q = select(Event).where(Event.inbox_name == inbox_name).order_by(Event.created_at.desc()).limit(100)
    if status:
        q = select(Event).where(Event.inbox_name == inbox_name, Event.status == status).order_by(Event.created_at.desc()).limit(100)
    return list(db.scalars(q).all())


@router.get("/inbox/events/{event_id}", response_model=EventOut)
def get_event(event_id: str, db: DBSession = Depends(get_db)):
    ev = db.get(Event, event_id)
    if not ev:
        raise HTTPException(404, "event not found")
    return ev


@router.post("/inbox/process-one")
def process_one(inbox_name: str = "default"):
    did = worker_mod.process_one(inbox_name)
    return {"processed": did, "inbox_name": inbox_name}


# --- Timers ---
@router.post("/timers", response_model=TimerOut, status_code=201)
def create_timer(body: TimerIn, db: DBSession = Depends(get_db)):
    if body.kind not in ("follow_up", "schedule"):
        raise HTTPException(422, "kind must be follow_up or schedule")
    fire_at = body.fire_at
    if body.delay_seconds is not None:
        fire_at = utcnow() + timedelta(seconds=body.delay_seconds)
    if body.kind == "follow_up" and fire_at is None:
        raise HTTPException(422, "follow_up requires fire_at or delay_seconds")
    if body.kind == "schedule" and not (body.cron_expr or body.interval_seconds or fire_at):
        raise HTTPException(422, "schedule requires cron_expr, interval_seconds or fire_at")
    return timers_mod.create_timer(
        db, inbox_name=body.inbox_name, kind=body.kind, fire_at=fire_at,
        cron_expr=body.cron_expr, interval_seconds=body.interval_seconds,
        event_type=body.event_type, event_payload=body.event_payload,
    )


@router.get("/timers", response_model=list[TimerOut])
def list_timers(db: DBSession = Depends(get_db)):
    return list(db.scalars(select(Timer).order_by(Timer.created_at.desc()).limit(100)).all())


@router.delete("/timers/{timer_id}")
def cancel_timer(timer_id: str, db: DBSession = Depends(get_db)):
    t = db.get(Timer, timer_id)
    if not t:
        raise HTTPException(404, "timer not found")
    t.status = "cancelled"
    db.commit()
    return {"id": t.id, "status": t.status}


@router.post("/timers/fire-due")
def fire_due(db: DBSession = Depends(get_db)):
    return {"event_ids": timers_mod.fire_due_timers(db)}


# --- Memory ---
@router.post("/memory", response_model=MemoryOut, status_code=201)
def put_memory(body: MemoryIn, db: DBSession = Depends(get_db)):
    return memory_mod.put(db, namespace=body.namespace, key=body.key, value=body.value, category=body.category)


@router.get("/memory", response_model=list[MemoryOut])
def list_memory(namespace: str = "default", category: str | None = None, db: DBSession = Depends(get_db)):
    return memory_mod.list_entries(db, namespace=namespace, category=category)


@router.delete("/memory/{key}")
def delete_memory(key: str, namespace: str = "default", db: DBSession = Depends(get_db)):
    if not memory_mod.delete(db, namespace=namespace, key=key):
        raise HTTPException(404, "memory key not found")
    return {"deleted": key}


# --- Outbox ---
@router.post("/outbox/send", response_model=OutboxOut, status_code=201)
def send_outbox(body: OutboxIn, db: DBSession = Depends(get_db)):
    return outbox_mod.send(db, content=body.content, channel=body.channel, recipient=body.recipient)


@router.get("/outbox", response_model=list[OutboxOut])
def list_outbox(db: DBSession = Depends(get_db)):
    return list(db.scalars(select(OutboxMessage).order_by(OutboxMessage.created_at.desc()).limit(100)).all())


# --- Permissions ---
@router.get("/permissions/mode")
def get_mode(db: DBSession = Depends(get_db)):
    return {"mode": perm_mod.get_mode(db)}


@router.put("/permissions/mode")
def set_mode(body: PermissionModeIn, db: DBSession = Depends(get_db)):
    try:
        return {"mode": perm_mod.set_mode(db, body.mode)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/permissions/requests")
def list_requests(status: str = "pending", db: DBSession = Depends(get_db)):
    rows = db.scalars(select(PermissionRequest).where(PermissionRequest.status == status).order_by(PermissionRequest.created_at.desc())).all()
    return [{"id": r.id, "tool_name": r.tool_name, "tool_args": r.tool_args, "status": r.status, "run_id": r.run_id} for r in rows]


@router.post("/permissions/requests/{request_id}/approve")
def approve(request_id: str, body: DecideIn | None = None, db: DBSession = Depends(get_db)):
    req = perm_mod.decide(db, request_id, approve=True, reason=(body.reason if body else None))
    if not req:
        raise HTTPException(404, "request not found")
    return {"id": req.id, "status": req.status}


@router.post("/permissions/requests/{request_id}/deny")
def deny(request_id: str, body: DecideIn | None = None, db: DBSession = Depends(get_db)):
    req = perm_mod.decide(db, request_id, approve=False, reason=(body.reason if body else None))
    if not req:
        raise HTTPException(404, "request not found")
    return {"id": req.id, "status": req.status}


# --- Sessions / Runs (observability) ---
@router.get("/sessions")
def list_sessions(db: DBSession = Depends(get_db)):
    rows = db.scalars(select(Session).order_by(Session.created_at.desc()).limit(100)).all()
    return [{"id": s.id, "inbox_name": s.inbox_name, "status": s.status, "title": s.title} for s in rows]


@router.get("/runs")
def list_runs(db: DBSession = Depends(get_db)):
    rows = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(100)).all()
    return [{"id": r.id, "session_id": r.session_id, "event_id": r.event_id, "status": r.status, "output": r.output, "error": r.error, "tool_calls": r.tool_calls} for r in rows]
