"""Agent Loop — one Run: event -> load memory -> LLM/tools -> outbox -> persist -> exit.

The agent does NOT stay alive between runs. A run that hits a manual
permission gate ends as `waiting_approval` (deferred tool call): the
pending PermissionRequest is the durable resume point.
"""
from __future__ import annotations

import json

from ..llm.base import BaseLLM
from ..llm.claude import get_llm
from ..models import Event, Run, Session, utcnow
from . import inbox as inbox_mod
from . import memory as memory_mod
from . import outbox as outbox_mod
from . import permissions as perm_mod
from .tools import TOOL_SPECS, execute_tool

SYSTEM_TEMPLATE = """You are an always-on agent. You wake up for one run, do the work, and sleep.
You are not continuously running — timers and new events will wake you again.

# Memory
{memory}

# Rules
- Use tools when they help. `remember` saves facts for future runs.
- Use `set_followup_timer` when the user asks to be reminded or followed up later.
- Keep replies concise.
"""


def get_or_create_session(db, inbox_name: str) -> Session:
    from sqlalchemy import select

    s = db.scalars(select(Session).where(Session.inbox_name == inbox_name, Session.status == "active").order_by(Session.created_at.asc())).first()
    if s is None:
        s = Session(inbox_name=inbox_name, title=f"session:{inbox_name}")
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def run_event(db, event: Event, *, llm: BaseLLM | None = None, worker_id: str = "worker-1") -> Run:
    llm = llm or get_llm()
    session = get_or_create_session(db, event.inbox_name)
    run = Run(session_id=session.id, event_id=event.id, status="running")
    db.add(run)
    db.commit()
    db.refresh(run)

    lock = inbox_mod.inbox_lock(event.inbox_name)
    try:
        memory_text = memory_mod.load_context(db, namespace=event.inbox_name)
        system = SYSTEM_TEMPLATE.format(memory=memory_text)
        user_content = json.dumps(event.payload, ensure_ascii=False) if event.payload else event.type
        messages: list[dict] = [{"role": "user", "content": user_content}]
        tool_log: list[dict] = []
        final_text = ""

        for _ in range(5):  # bounded tool loop per run
            resp = llm.complete(system=system, messages=messages, tools=TOOL_SPECS)
            if not resp.tool_calls:
                final_text = resp.text
                break
            messages.append({"role": "assistant_tool_call", "calls": [{"id": c.id, "name": c.name, "args": c.args} for c in resp.tool_calls]})
            for call in resp.tool_calls:
                # Permission gate — may raise DeferredToolCall / PermissionDenied.
                perm_mod.check(db, tool_name=call.name, tool_args=call.args, run_id=run.id)
                result = execute_tool(db, name=call.name, args=call.args, inbox_name=event.inbox_name, namespace=event.inbox_name)
                tool_log.append({"tool": call.name, "args": call.args, "result": result})
                messages.append({"role": "tool", "content": result, "tool_call_id": call.id})
            # loop again so the LLM can summarise tool results
        else:
            final_text = final_text or "(tool loop limit reached)"

        run.tool_calls = tool_log
        run.output = final_text
        run.status = "completed"
        run.finished_at = utcnow()
        db.commit()
        if final_text:
            outbox_mod.send(db, content=final_text, session_id=session.id, run_id=run.id)
        inbox_mod.mark_done(db, event)
    except perm_mod.DeferredToolCall as deferred:
        run.status = "waiting_approval"
        run.error = str(deferred)
        run.finished_at = utcnow()
        db.commit()
        # Event goes back to pending so it can resume after approval; the
        # PermissionRequest row is the durable record of where it stopped.
        event.status = "pending"
        event.locked_by = None
        db.commit()
    except perm_mod.PermissionDenied as denied:
        run.status = "failed"
        run.error = str(denied)
        run.finished_at = utcnow()
        db.commit()
        inbox_mod.mark_failed(db, event, str(denied))
    except Exception as exc:
        run.status = "failed"
        run.error = str(exc)
        run.finished_at = utcnow()
        db.commit()
        inbox_mod.mark_failed(db, event, str(exc))
    finally:
        db.refresh(run)
    return run
