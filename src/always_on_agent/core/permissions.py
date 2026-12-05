"""Primitive 4: Permissions.

Modes (runtime-switchable, stored in AppSetting `permission_mode`):
  allow_all — every tool runs.
  deny_all  — no tool runs.
  manual    — safe tools auto-allow; all others create a PermissionRequest
              and the run pauses as waiting_approval (Deferred tool call, Phase 2
              entry point — see core/agent_loop.py).
Auto mode (classifier-based blocking) is Phase 2: see docs/ARCHITECTURE.md.
"""
from __future__ import annotations

from ..config import get_settings
from ..models import AppSetting, PermissionRequest, utcnow

SAFE_TOOLS = {"current_time", "memory_read", "list_timers"}


class PermissionDenied(Exception):
    pass


class DeferredToolCall(Exception):
    """Raised in manual mode: the run must pause until a human decides."""

    def __init__(self, request: PermissionRequest):
        self.request = request
        super().__init__(f"tool {request.tool_name} awaiting approval (request {request.id})")


def get_mode(db) -> str:
    row = db.get(AppSetting, "permission_mode")
    return row.value if row and row.value else get_settings().permission_mode


def set_mode(db, mode: str) -> str:
    if mode not in ("allow_all", "deny_all", "manual"):
        raise ValueError(f"invalid permission mode: {mode}")
    row = db.get(AppSetting, "permission_mode")
    if row is None:
        db.add(AppSetting(key="permission_mode", value=mode))
    else:
        row.value = mode
    db.commit()
    return mode


def check(db, *, tool_name: str, tool_args: dict, run_id: str | None) -> None:
    """Raise PermissionDenied or DeferredToolCall if the call may not proceed."""
    mode = get_mode(db)
    if mode == "allow_all":
        return
    if mode == "deny_all":
        raise PermissionDenied(f"tool {tool_name} denied (mode=deny_all)")
    # manual
    if tool_name in SAFE_TOOLS:
        return
    req = PermissionRequest(run_id=run_id, tool_name=tool_name, tool_args=tool_args, status="pending")
    db.add(req)
    db.commit()
    db.refresh(req)
    raise DeferredToolCall(req)


def decide(db, request_id: str, *, approve: bool, reason: str | None = None) -> PermissionRequest | None:
    req = db.get(PermissionRequest, request_id)
    if req is None:
        return None
    req.status = "approved" if approve else "denied"
    req.reason = reason
    req.decided_at = utcnow()
    db.commit()
    db.refresh(req)
    return req
