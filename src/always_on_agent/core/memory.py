"""Primitive 3: Memory — DB-backed, survives worker death.

Categories: instruction (standing user instructions), memo, progress, system.
Loaded at the start of every run and rendered into the LLM context.
Dreaming (Phase 2 consolidation) operates on this same store — see core/dreaming.py.
"""
from __future__ import annotations

from sqlalchemy import select

from ..models import MemoryEntry


def put(db, *, namespace="default", key: str, value: str = "", category="memo", value_json=None) -> MemoryEntry:
    entry = db.scalar(select(MemoryEntry).where(MemoryEntry.namespace == namespace, MemoryEntry.key == key))
    if entry is None:
        entry = MemoryEntry(namespace=namespace, key=key, value=value, category=category, value_json=value_json)
        db.add(entry)
    else:
        entry.value = value
        entry.category = category
        entry.value_json = value_json
    db.commit()
    db.refresh(entry)
    return entry


def get(db, *, namespace="default", key: str) -> MemoryEntry | None:
    return db.scalar(select(MemoryEntry).where(MemoryEntry.namespace == namespace, MemoryEntry.key == key))


def list_entries(db, *, namespace="default", category: str | None = None) -> list[MemoryEntry]:
    q = select(MemoryEntry).where(MemoryEntry.namespace == namespace)
    if category:
        q = q.where(MemoryEntry.category == category)
    return list(db.scalars(q.order_by(MemoryEntry.key.asc())).all())


def delete(db, *, namespace="default", key: str) -> bool:
    entry = get(db, namespace=namespace, key=key)
    if entry is None:
        return False
    db.delete(entry)
    db.commit()
    return True


def load_context(db, *, namespace="default", max_entries: int = 50) -> str:
    """Render memory as a compact text block for the LLM prompt."""
    entries = list_entries(db, namespace=namespace)[:max_entries]
    if not entries:
        return "(no memory yet)"
    lines = [f"- [{e.category}] {e.key}: {e.value}" for e in entries]
    return "\n".join(lines)
