"""CLI: aoa serve | aoa worker | aoa scheduler | aoa send | aoa demo"""
from __future__ import annotations

import argparse
import asyncio
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aoa", description="Always-on Agent Platform")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="run the API server")
    sub.add_parser("worker", help="run worker+scheduler loop")
    sub.add_parser("scheduler", help="run scheduler only")
    s = sub.add_parser("send", help="enqueue an event")
    s.add_argument("text")
    s.add_argument("--source-id", default=None)
    sub.add_parser("demo", help="end-to-end demo on SQLite + mock LLM")
    args = p.parse_args(argv)

    from .db import init_db

    init_db()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("always_on_agent.main:app", host="0.0.0.0", port=8000)
    elif args.cmd == "worker":
        from .core.worker import worker_loop

        asyncio.run(worker_loop())
    elif args.cmd == "scheduler":
        from .core.worker import scheduler_loop

        asyncio.run(scheduler_loop())
    elif args.cmd == "send":
        from .core import inbox as inbox_mod
        from .db import session_factory

        db = session_factory()()
        try:
            ev = inbox_mod.enqueue(db, source="cli", source_id=args.source_id, type="message", payload={"text": args.text})
            print(f"enqueued event {ev.id}")
        except inbox_mod.DuplicateEvent as dup:
            print(f"duplicate — existing event {dup.existing.id}")
        finally:
            db.close()
    elif args.cmd == "demo":
        return _demo()
    return 0


def _demo() -> int:
    from .core import inbox as inbox_mod
    from .core import memory as memory_mod
    from .core import worker as worker_mod
    from .db import session_factory

    db = session_factory()()
    try:
        memory_mod.put(db, namespace="default", key="user_name", value="Demo User", category="instruction")
        inbox_mod.enqueue(db, source="demo", source_id="demo-1", type="message", payload={"text": "hello, always-on agent"})
        inbox_mod.enqueue(db, source="demo", source_id="demo-2", type="message", payload={"action": "remember", "key": "favourite", "value": "coffee"})
    finally:
        db.close()
    while worker_mod.process_one("default"):
        pass
    db = session_factory()()
    try:
        from sqlalchemy import select

        from .models import OutboxMessage

        for m in db.scalars(select(OutboxMessage).order_by(OutboxMessage.created_at.asc())).all():
            print(f"OUTBOX [{m.status}] {m.content}")
        print("MEMORY favourite =", (memory_mod.get(db, namespace="default", key="favourite").value if memory_mod.get(db, namespace="default", key="favourite") else None))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
