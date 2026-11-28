"""The server-sent event stream: replay from Last-Event-ID, reset for an id it no longer has, heartbeats, the JSON
reconciliation endpoint, and (through a real uvicorn server) no GZip buffering and generator exit on disconnect."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns_studio.api import events as ev
from bns_studio.database import Database, upgrade
from bns_studio.database.events import publish, since
from bns_studio.jobs import JobManager, Supervisor
from bns_studio.main import create_app
from bns_studio.settings import Settings


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


def add(db, n: int, topic: str = "job") -> list[int]:
    out = []
    for i in range(n):
        with db.session() as s:
            out.append(publish(s, topic, f"{topic}.test", f"e{i}", revision=i + 1, payload={"i": i}).seq)
    return out


def collect(db, after, *, loops: int = 1, **kw) -> list[str]:
    """Frames of one stream that ends after `loops` polls (a client that then disconnects)."""
    calls = {"n": 0}

    async def disconnected() -> bool:
        calls["n"] += 1
        return calls["n"] > loops

    async def run() -> list[str]:
        return [f async for f in ev.event_stream(db, after, disconnected, poll=0.01, **kw)]

    return asyncio.run(run())


def parse(frames: list[str]) -> list[dict]:
    out = []
    for f in frames:
        if f.startswith(":") or f.startswith("retry:"):
            out.append({"comment": f.strip()})
            continue
        fields = dict(line.split(": ", 1) for line in f.strip().split("\n"))
        out.append({"id": int(fields["id"]) if "id" in fields else None, "event": fields["event"],
                    "data": json.loads(fields["data"])})
    return out


def test_events_replay_after_the_last_event_id(db):
    seqs = add(db, 5)
    frames = parse(collect(db, seqs[1]))
    assert frames[0] == {"comment": "retry: 3000"}
    assert frames[1]["event"] == "hello" and frames[1]["id"] == seqs[1]
    replay = frames[2:]
    assert [f["id"] for f in replay] == seqs[2:] and {f["event"] for f in replay} == {"job"}
    assert set(replay[0]["data"]) == {"seq", "topic", "type", "entity_id", "revision", "payload", "ts"}
    assert replay[0]["data"]["seq"] == seqs[2] and replay[0]["data"]["payload"] == {"i": 2}


def test_events_without_a_position_start_at_the_newest_event(db):
    add(db, 3)
    frames = parse(collect(db, None))
    assert frames[1]["event"] == "hello" and frames[1]["id"] == 3 and len(frames) == 2


def test_events_header_wins_over_the_query():
    assert ev.start_position("7", 2) == 7
    assert ev.start_position(None, 2) == 2
    assert ev.start_position("not-a-number", 2) == 2


def test_events_reset_when_the_id_is_older_than_the_kept_events(db, tmp_path):
    seqs = add(db, 10)
    removed = Supervisor(JobManager(db, tmp_path, owner="t")).prune(keep=3)
    assert removed == 7
    frames = parse(collect(db, 2))
    assert frames[1]["event"] == "reset" and frames[1]["id"] == seqs[-1]
    assert frames[1]["data"] == {"requested": 2, "oldest_seq": 8, "last_seq": 10, "instance": ""}
    assert parse(collect(db, 7))[1]["event"] == "hello"        # 8 is the next one and still kept
    assert parse(collect(db, 99))[1]["event"] == "reset"       # an id this database never issued
    with db.session() as s:
        assert [e.seq for e in since(s, 0)] == [8, 9, 10]


def test_events_new_events_follow_the_replay(db):
    add(db, 1)

    async def run() -> list[str]:
        calls = {"n": 0}

        async def disconnected() -> bool:
            calls["n"] += 1
            if calls["n"] == 3:
                await asyncio.to_thread(add, db, 2, "run")     # committed while the stream is open
            return calls["n"] > 6

        return [f async for f in ev.event_stream(db, 1, disconnected, poll=0.01)]

    frames = parse(asyncio.run(run()))
    assert [(f["id"], f["event"]) for f in frames[2:]] == [(2, "run"), (3, "run")]


def test_events_heartbeat_comment_when_quiet(db):
    frames = collect(db, None, loops=50, heartbeat=0.05, max_seconds=0.4)
    assert ": heartbeat\n\n" in frames


def test_events_only_committed_changes_are_streamed(db):
    add(db, 1)
    with pytest.raises(RuntimeError):
        with db.session() as s:
            publish(s, "job", "job.test", "x")
            raise RuntimeError("rolled back")
    frames = parse(collect(db, 0))
    assert [f["id"] for f in frames[2:]] == [1]


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    app = create_app(settings)
    app.state.jobs_autostart = False
    with TestClient(app, base_url=f"http://127.0.0.1:{settings.port}") as c:
        yield c


def test_events_since_is_the_rest_reconciliation(client):
    db = client.app.state.db
    seqs = add(db, 4)
    page = client.get("/api/v1/events/since", params={"after": seqs[0], "limit": 2}).json()
    assert [e["seq"] for e in page["events"]] == seqs[1:3] and page["last_seq"] == seqs[-1] and not page["reset"]
    assert client.get("/api/v1/events/since", params={"after": 10_000}).json()["reset"] is True
    assert client.get("/api/v1/events/since", params={"after": -1}).status_code == 422


def test_events_json_answers_are_still_compressed(client):
    add(client.app.state.db, 40)                              # GZip is active for ordinary responses
    r = client.get("/api/v1/events/since", headers={"accept-encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_events_stream_is_not_gzipped_and_a_disconnect_ends_it(tmp_path):
    """Through uvicorn with the full middleware stack (Guard, GZip): the first frames arrive while the stream is
    open (nothing buffers it), a committed event reaches the client, and closing the client ends the generator."""
    port = _free_port()
    settings = Settings(port=port, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    app = create_app(settings)
    app.state.jobs_autostart = False
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        baseline = ev.STREAMS.open
        with httpx.Client(timeout=10) as http:
            with http.stream("GET", f"http://127.0.0.1:{port}/api/v1/events",
                             headers={"accept-encoding": "gzip, deflate, br", "last-event-id": "0"}) as r:
                assert r.status_code == 200
                assert r.headers["content-type"].startswith("text/event-stream")
                assert "content-encoding" not in r.headers and r.headers["cache-control"].startswith("no-cache")
                lines = r.iter_lines()
                assert next(lines) == "retry: 3000"
                got = []
                t0 = time.monotonic()
                for line in lines:
                    got.append(line)
                    if line.startswith("event: hello"):
                        add(app.state.db, 1)                  # a change committed after the stream opened
                    if line.startswith("data: ") and '"job.test"' in line:
                        break
                assert time.monotonic() - t0 < 5 and "event: job" in got
                assert ev.STREAMS.open == baseline + 1
        for _ in range(60):                                   # the server notices the closed connection
            if ev.STREAMS.open == baseline:
                break
            time.sleep(0.05)
        assert ev.STREAMS.open == baseline
    finally:
        server.should_exit = True
        thread.join(10)


def test_events_an_overlong_or_non_ascii_id_is_ignored():
    """Python refuses integers above 4,300 digits (a 500 before); non-ASCII digits are not ids either."""
    assert ev.start_position("9" * 5000, 2) == 2
    assert ev.start_position("1" * 19, None) is None
    assert ev.start_position("٣", 4) == 4 and ev.start_position("²", 4) == 4
    assert ev.start_position(" 123456789012345678 ", None) == 123456789012345678


def test_events_hello_and_reset_name_the_server_instance(db):
    add(db, 2)
    hello = parse(collect(db, 1, instance="i-1"))[1]
    assert hello["event"] == "hello" and hello["data"]["instance"] == "i-1"
    reset = parse(collect(db, 99, instance="i-1"))[1]
    assert reset["event"] == "reset" and reset["data"]["instance"] == "i-1"


def test_events_the_api_refuses_an_overlong_query_position(client):
    assert client.get("/api/v1/events", params={"after": "9" * 5000}).status_code == 422
    assert client.get("/api/v1/events/since", params={"after": "9" * 5000}).status_code == 422
