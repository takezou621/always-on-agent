"""Primitive 5: Outbox — the only way the agent talks to the user.

Messages are persisted first, then delivered by a pluggable sender
(console by default, webhook when AOA_OUTBOX_WEBHOOK_URL is set).
Persist-first means a crashed worker never silently loses a message.
"""
from __future__ import annotations

import sys

import httpx

from ..config import get_settings
from ..models import OutboxMessage, utcnow


def _deliver(msg: OutboxMessage) -> None:
    settings = get_settings()
    if msg.channel == "webhook" or settings.outbox_webhook_url:
        url = settings.outbox_webhook_url
        if not url:
            raise RuntimeError("webhook channel selected but AOA_OUTBOX_WEBHOOK_URL is not set")
        httpx.post(url, json={"id": msg.id, "recipient": msg.recipient, "content": msg.content}, timeout=10).raise_for_status()
    else:
        # console sender (demo/default)
        print(f"[outbox:{msg.channel}] -> {msg.recipient or 'user'}: {msg.content}", file=sys.stderr, flush=True)


def send(db, *, content: str, channel="console", recipient=None, session_id=None, run_id=None) -> OutboxMessage:
    msg = OutboxMessage(content=content, channel=channel, recipient=recipient, session_id=session_id, run_id=run_id, status="pending")
    db.add(msg)
    db.commit()
    db.refresh(msg)
    try:
        _deliver(msg)
        msg.status = "sent"
        msg.sent_at = utcnow()
    except Exception as exc:  # delivery failure is recorded, not raised into the run
        msg.status = "failed"
        msg.error = str(exc)
    db.commit()
    db.refresh(msg)
    return msg
