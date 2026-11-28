"""Recording a committed change: the server-sent event stream (events), the sync boundary (change_journal) and,
when a user changed something, the audit log. Call inside the same session as the change, so the record and the
change commit together; SSE readers only ever see changes that exist in the database."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bns_studio.database.models import AuditLog, ChangeJournal, Event


def publish(s: Session, topic: str, type_: str, entity_id: str | None = None, *, revision: int | None = None,
            payload: dict[str, Any] | None = None, journal: str | None = None, audit: dict[str, Any] | None = None,
            action: str | None = None) -> Event:
    """Append an event; `journal` (the entity name) also appends to the change journal; `audit` (a structured
    difference) also writes the audit log with `action`."""
    e = Event(topic=topic, type=type_, entity_id=entity_id, revision=revision, payload=payload or {})
    s.add(e)
    if journal and entity_id is not None:
        s.add(ChangeJournal(entity=journal, entity_id=entity_id, op=action or type_, revision=revision))
    if audit is not None and entity_id is not None:
        s.add(AuditLog(entity=journal or topic, entity_id=entity_id, action=action or type_, revision=revision,
                       diff=audit))
    s.flush()
    return e


def last_seq(s: Session) -> int:
    return int(s.scalar(select(func.max(Event.seq))) or 0)


def since(s: Session, seq: int, limit: int = 1000) -> list[Event]:
    return list(s.scalars(select(Event).where(Event.seq > seq).order_by(Event.seq).limit(limit)))
