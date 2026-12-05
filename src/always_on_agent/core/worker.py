"""Worker + Scheduler loops.

Design: the process sleeps (polls cheaply) until there is work.
- Worker: claims pending events one at a time per inbox, runs Agent Loop.
- Scheduler: fires due timers into the Inbox.
PostgreSQL LISTEN/NOTIFY can replace polling later without changing
the primitives; polling keeps SQLite demo + Postgres on one code path.
"""
from __future__ import annotations

import asyncio

from ..config import get_settings
from ..db import session_factory
from . import inbox as inbox_mod
from . import timers as timers_mod
from .agent_loop import run_event


def process_one(inbox_name: str = "default") -> bool:
    """Claim and run one event. Returns True if work was done."""
    settings = get_settings()
    db = session_factory()()
    try:
        lock = inbox_mod.inbox_lock(inbox_name)
        if not lock.acquire(blocking=False):
            return False  # another run for this inbox is in flight in-process
        try:
            event = inbox_mod.claim_next(db, inbox_name=inbox_name, worker_id=settings.worker_id)
            if event is None:
                return False
            run_event(db, event, worker_id=settings.worker_id)
            return True
        finally:
            lock.release()
    finally:
        db.close()


def fire_timers_once() -> list[str]:
    db = session_factory()()
    try:
        return timers_mod.fire_due_timers(db)
    finally:
        db.close()


async def worker_loop(stop: asyncio.Event | None = None) -> None:
    settings = get_settings()
    stop = stop or asyncio.Event()
    while not stop.is_set():
        did = False
        db = session_factory()()
        try:
            names = inbox_mod.list_inboxes(db)
        finally:
            db.close()
        for name in names:
            if await asyncio.to_thread(process_one, name):
                did = True
        await asyncio.to_thread(fire_timers_once)
        if not did:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_seconds)
            except asyncio.TimeoutError:
                pass


async def scheduler_loop(stop: asyncio.Event | None = None) -> None:
    """Standalone scheduler loop (timers only) — worker_loop already fires
    timers too; use this when running scheduler as a separate process."""
    settings = get_settings()
    stop = stop or asyncio.Event()
    while not stop.is_set():
        await asyncio.to_thread(fire_timers_once)
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.scheduler_poll_seconds)
        except asyncio.TimeoutError:
            pass
