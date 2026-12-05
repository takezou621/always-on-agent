"""Example tools (3). Every call passes through the Permission gate first.
Credentials never live here — Phase 2 Credential Proxy will inject them
at call time from outside the agent process (see docs/ARCHITECTURE.md).
"""
from __future__ import annotations

from datetime import timedelta

from ..llm.base import ToolSpec
from ..models import utcnow
from . import memory as memory_mod
from . import timers as timers_mod

TOOL_SPECS = [
    ToolSpec(name="current_time", description="Get the current UTC time.", input_schema={"type": "object", "properties": {}}),
    ToolSpec(
        name="remember",
        description="Save a fact to long-term memory.",
        input_schema={"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}, "category": {"type": "string"}}, "required": ["key", "value"]},
    ),
    ToolSpec(
        name="set_followup_timer",
        description="Set a one-shot follow-up timer that will wake the agent later.",
        input_schema={"type": "object", "properties": {"delay_seconds": {"type": "integer"}, "message": {"type": "string"}}, "required": ["delay_seconds"]},
    ),
]


def execute_tool(db, *, name: str, args: dict, inbox_name: str = "default", namespace: str = "default") -> str:
    if name == "current_time":
        return utcnow().isoformat()
    if name == "remember":
        entry = memory_mod.put(db, namespace=namespace, key=args["key"], value=str(args.get("value", "")), category=args.get("category", "memo"))
        return f"remembered {entry.key}={entry.value}"
    if name == "set_followup_timer":
        delay = int(args.get("delay_seconds", 60))
        t = timers_mod.create_timer(
            db,
            inbox_name=inbox_name,
            kind="follow_up",
            fire_at=utcnow() + timedelta(seconds=delay),
            event_type="follow_up",
            event_payload={"text": args.get("message", "follow up"), "action": "follow_up"},
        )
        return f"timer {t.id} fires at {t.next_fire_at.isoformat() if t.next_fire_at else delay}"
    raise ValueError(f"unknown tool: {name}")
