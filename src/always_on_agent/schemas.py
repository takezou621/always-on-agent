from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EventIn(BaseModel):
    inbox_name: str = "default"
    source: str = "http"
    source_id: str | None = None
    type: str = "message"
    payload: dict[str, Any] = Field(default_factory=dict)


class EventOut(BaseModel):
    id: str
    inbox_name: str
    source: str
    source_id: str | None
    type: str
    payload: dict
    status: str
    attempts: int
    error: str | None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class TimerIn(BaseModel):
    inbox_name: str = "default"
    kind: str  # follow_up | schedule
    fire_at: datetime | None = None
    delay_seconds: int | None = None
    cron_expr: str | None = None
    interval_seconds: int | None = None
    event_type: str = "timer"
    event_payload: dict[str, Any] = Field(default_factory=dict)


class TimerOut(BaseModel):
    id: str
    inbox_name: str
    kind: str
    status: str
    fire_at: datetime | None
    cron_expr: str | None
    interval_seconds: int | None
    next_fire_at: datetime | None
    last_fired_at: datetime | None
    event_type: str
    event_payload: dict

    model_config = {"from_attributes": True}


class MemoryIn(BaseModel):
    namespace: str = "default"
    key: str
    value: str = ""
    category: str = "memo"


class MemoryOut(BaseModel):
    id: str
    namespace: str
    key: str
    category: str
    value: str

    model_config = {"from_attributes": True}


class OutboxIn(BaseModel):
    content: str
    channel: str = "console"
    recipient: str | None = None


class OutboxOut(BaseModel):
    id: str
    channel: str
    recipient: str | None
    content: str
    status: str
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class PermissionModeIn(BaseModel):
    mode: str


class DecideIn(BaseModel):
    reason: str | None = None
