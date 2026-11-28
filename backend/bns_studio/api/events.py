"""Server-sent events: every committed change, in one sequence for all topics (GET /api/v1/events).

The `events` table is the source of truth (bns_studio.database.events.publish writes a row in the same transaction
as the change it describes); the stream polls it, so there is no in-memory broker that a restart could lose and a
client never sees a change that was rolled back.

Protocol (text/event-stream):
- `retry: 3000` first: the browser reconnects 3 s after a lost connection, sending Last-Event-ID;
- `event: hello` with `id:` the position the stream starts from (the browser then remembers it) and `instance`, the
  id of this server process: a client that sees a new instance refetches everything (the database may have been
  restored from a backup while the server was stopped, so its sequence numbers can repeat);
- replay of every event with seq > Last-Event-ID (header, else `?after=`), then new events as they are committed:
  `id: <seq>`, `event: <topic>` (job, run, experiment, project, migration, artifact, system),
  `data: {"seq", "topic", "type", "entity_id", "revision", "payload", "ts"}`;
- `event: reset` instead of a replay when the requested id is older than the oldest kept event or unknown to this
  database: the client refetches through REST and continues from the reset's `id`;
- a `: heartbeat` comment after 15 s without output (keeps proxies and the browser from timing out).
Without Last-Event-ID or `after`, the stream starts at the newest event (no replay).

GZip never buffers this response: Starlette's GZipMiddleware excludes text/event-stream (tested). A client that
disconnects ends the generator within one poll interval.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, FastAPI, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from bns_studio.database import Database, uuid7
from bns_studio.database.events import since
from bns_studio.database.models import Event

router = APIRouter(prefix="/api/v1/events", tags=["events"])

POLL_SECONDS = 0.5
HEARTBEAT_SECONDS = 15.0
RETRY_MS = 3000
BATCH = 500


class StreamCounters:
    """Open streams of this process (tests prove that a disconnect ends the generator)."""

    def __init__(self) -> None:
        self.open = self.opened = self.closed = 0


STREAMS = StreamCounters()


class EventItem(BaseModel):
    seq: int
    topic: str
    type: str
    entity_id: str | None
    revision: int | None
    payload: dict
    ts: str


class EventPage(BaseModel):
    events: list[EventItem]
    last_seq: int = Field(description="the newest event's sequence number (0: none)")
    oldest_seq: int | None = Field(description="the oldest event still kept")
    reset: bool = Field(description="`after` is older than the oldest kept event or unknown: refetch through REST")


class EventStreamResponse(StreamingResponse):
    media_type = "text/event-stream"


def install(app: FastAPI) -> None:
    app.state.events_closing = False
    app.state.instance = uuid7()                 # this server process (sent in `hello` and `reset`)

    def stop(app: FastAPI) -> None:
        app.state.events_closing = True

    app.state.on_stop.append(stop)


def item(e: Event) -> dict:
    return {"seq": e.seq, "topic": e.topic, "type": e.type, "entity_id": e.entity_id, "revision": e.revision,
            "payload": e.payload or {}, "ts": e.ts}


def bounds(db: Database) -> tuple[int | None, int]:
    with db.session() as s:
        oldest, last = s.execute(select(func.min(Event.seq), func.max(Event.seq))).one()
    return oldest, int(last or 0)


def needs_reset(after: int, oldest: int | None, last: int) -> bool:
    if after <= 0:
        return False
    if after > last:                         # an id this database never issued (it was recreated or restored)
        return True
    return oldest is not None and after < oldest - 1          # events after `after` were pruned


def read(db: Database, after: int, limit: int) -> list[dict]:
    with db.session() as s:
        return [item(e) for e in since(s, after, limit)]


def frame(event: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


MAX_ID_DIGITS = 18                           # an event id fits a signed 64-bit integer


def start_position(header: str | None, after: int | None) -> int | None:
    """Last-Event-ID (sent by the browser on reconnection) wins over `?after=` (the URL it reconnects to); an id
    that is not 1-18 ASCII digits is ignored (never parsed: Python refuses integers above 4,300 digits)."""
    if header is not None and re.fullmatch(rf"[0-9]{{1,{MAX_ID_DIGITS}}}", header.strip()):
        return int(header.strip())
    return after


async def event_stream(db: Database, after: int | None, is_disconnected: Callable[[], Awaitable[bool]], *,
                       closing: Callable[[], bool] = lambda: False, poll: float = POLL_SECONDS,
                       heartbeat: float = HEARTBEAT_SECONDS, max_seconds: float | None = None,
                       instance: str = "") -> AsyncIterator[str]:
    STREAMS.open += 1
    STREAMS.opened += 1
    began = time.monotonic()
    try:
        yield f"retry: {RETRY_MS}\n\n"
        oldest, last = await run_in_threadpool(bounds, db)
        if after is not None and needs_reset(after, oldest, last):
            yield frame("reset", {"requested": after, "oldest_seq": oldest, "last_seq": last, "instance": instance},
                        last)
            cursor = last
        else:
            cursor = last if after is None else after
            yield frame("hello", {"after": cursor, "last_seq": last, "instance": instance}, cursor)
        quiet_since = time.monotonic()
        while True:
            if closing() or await is_disconnected():
                return
            if max_seconds is not None and time.monotonic() - began >= max_seconds:
                return
            rows = await run_in_threadpool(read, db, cursor, BATCH)
            for row in rows:
                yield frame(row["topic"], row, row["seq"])
                cursor = row["seq"]
            now = time.monotonic()
            if rows:
                quiet_since = now
                if len(rows) == BATCH:
                    continue                          # more to replay: no pause
            elif now - quiet_since >= heartbeat:
                yield ": heartbeat\n\n"
                quiet_since = now
            await asyncio.sleep(poll)
    finally:
        STREAMS.open -= 1
        STREAMS.closed += 1


@router.get("", response_class=EventStreamResponse,
            responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}},
                             "description": "the event stream (see the module description)"}})
async def stream_events(request: Request, after: int | None = Query(None, ge=0),
                        last_event_id: str | None = Header(None, alias="Last-Event-ID")) -> EventStreamResponse:
    """Server-sent events of every committed change; replays from Last-Event-ID (or `after`)."""
    app = request.app
    stream = event_stream(app.state.db, start_position(last_event_id, after), request.is_disconnected,
                          closing=lambda: bool(getattr(app.state, "events_closing", False)),
                          max_seconds=getattr(app.state, "events_max_seconds", None),
                          instance=getattr(app.state, "instance", ""))
    return EventStreamResponse(stream, headers={"cache-control": "no-cache, no-transform",
                                                "x-accel-buffering": "no"})


@router.get("/since", response_model=EventPage)
def list_events_since(request: Request, after: int = Query(0, ge=0),
                      limit: int = Query(500, ge=1, le=1000)) -> EventPage:
    """The same events as JSON, for reconciliation through REST (oldest first)."""
    db = request.app.state.db
    oldest, last = bounds(db)
    if needs_reset(after, oldest, last):
        return EventPage(events=[], last_seq=last, oldest_seq=oldest, reset=True)
    return EventPage(events=[EventItem(**r) for r in read(db, after, limit)], last_seq=last, oldest_seq=oldest,
                     reset=False)
