from datetime import timedelta

import pytest

from always_on_agent.core import inbox, memory, outbox, permissions, timers, worker
from always_on_agent.models import Event, OutboxMessage, Timer, utcnow
from sqlalchemy import select


def test_inbox_dedup(db):
    e1 = inbox.enqueue(db, source="http", source_id="abc", payload={"text": "hi"})
    with pytest.raises(inbox.DuplicateEvent) as exc:
        inbox.enqueue(db, source="http", source_id="abc", payload={"text": "hi again"})
    assert exc.value.existing.id == e1.id
    assert db.scalar(select(Event).where(Event.id == e1.id)).status == "pending"


def test_inbox_claim_once(db):
    inbox.enqueue(db, source="http", source_id="c1", payload={"text": "x"})
    claimed = inbox.claim_next(db, inbox_name="default", worker_id="w1")
    assert claimed is not None and claimed.status == "processing"
    assert inbox.claim_next(db, inbox_name="default", worker_id="w2") is None


def test_memory_roundtrip(db):
    memory.put(db, key="goal", value="ship MVP", category="instruction")
    assert memory.get(db, key="goal").value == "ship MVP"
    memory.put(db, key="goal", value="ship v2", category="instruction")
    assert memory.get(db, key="goal").value == "ship v2"
    assert "goal" in memory.load_context(db)
    assert memory.delete(db, key="goal") is True


def test_followup_timer_fires_into_inbox(db):
    timers.create_timer(db, kind="follow_up", fire_at=utcnow() - timedelta(seconds=1),
                        event_type="follow_up", event_payload={"text": "ping"})
    created = timers.fire_due_timers(db)
    assert len(created) == 1
    ev = db.get(Event, created[0])
    assert ev.source == "timer" and ev.payload["text"] == "ping"
    t = db.scalars(select(Timer)).first()
    assert t.status == "done"
    # firing again creates nothing new
    assert timers.fire_due_timers(db) == []


def test_schedule_timer_interval(db):
    timers.create_timer(db, kind="schedule", interval_seconds=60,
                        event_type="tick", event_payload={"text": "tick"})
    t = db.scalars(select(Timer)).first()
    assert t.next_fire_at is not None
    t.next_fire_at = utcnow() - timedelta(seconds=1)
    db.commit()
    created = timers.fire_due_timers(db)
    assert len(created) == 1
    db.refresh(t)
    nxt = t.next_fire_at if t.next_fire_at.tzinfo else t.next_fire_at.replace(tzinfo=utcnow().tzinfo)
    assert t.status == "active" and nxt > utcnow() - timedelta(seconds=5)


def test_outbox_persists_and_sends(db):
    msg = outbox.send(db, content="hello user")
    assert msg.status == "sent"
    assert db.scalars(select(OutboxMessage)).first().content == "hello user"


def test_permissions_modes(db):
    permissions.set_mode(db, "allow_all")
    permissions.check(db, tool_name="remember", tool_args={}, run_id=None)  # no raise
    permissions.set_mode(db, "deny_all")
    with pytest.raises(permissions.PermissionDenied):
        permissions.check(db, tool_name="remember", tool_args={}, run_id=None)
    permissions.set_mode(db, "manual")
    permissions.check(db, tool_name="current_time", tool_args={}, run_id=None)  # safe tool passes
    with pytest.raises(permissions.DeferredToolCall):
        permissions.check(db, tool_name="remember", tool_args={"key": "k"}, run_id="r1")
    permissions.set_mode(db, "allow_all")


def test_agent_loop_end_to_end(db):
    inbox.enqueue(db, source="test", source_id="e2e-1", payload={"text": "hello"})
    assert worker.process_one("default") is True
    ev = db.scalars(select(Event)).first()
    assert ev.status == "done"
    msgs = db.scalars(select(OutboxMessage)).all()
    assert msgs and "hello" in msgs[0].content


def test_agent_loop_remember_tool(db):
    inbox.enqueue(db, source="test", source_id="e2e-2", payload={"action": "remember", "key": "fav", "value": "coffee"})
    assert worker.process_one("default") is True
    assert memory.get(db, key="fav").value == "coffee"


def test_agent_loop_manual_permission_defers(db):
    permissions.set_mode(db, "manual")
    try:
        inbox.enqueue(db, source="test", source_id="e2e-3", payload={"action": "remember", "key": "k", "value": "v"})
        assert worker.process_one("default") is True
        from always_on_agent.models import PermissionRequest, Run
        assert db.scalars(select(PermissionRequest)).first() is not None
        run = db.scalars(select(Run)).first()
        assert run.status == "waiting_approval"
        ev = db.scalars(select(Event)).first()
        assert ev.status == "pending"  # resumable
    finally:
        permissions.set_mode(db, "allow_all")
