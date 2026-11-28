"""HTTP byte serving of a file the server chose itself (tile archives, artifacts): RFC 9110 ranges, streamed.

- `Range: bytes=a-b`, `bytes=a-` and `bytes=-n` answer 206 with Content-Range; a range past the end is clamped.
- No satisfiable range: 416 with `Content-Range: bytes */size`.
- Several ranges in one request: the server ignores the Range header and answers 200 with the whole file (RFC
  9110 allows a server to ignore Range; it avoids multipart/byteranges, which no client of the studio needs).
- A syntactically invalid Range header, or a unit other than bytes, is ignored (200).
- `If-Range` with the current strong ETag (or exact Last-Modified date) keeps the range; anything else gives 200.
- `If-None-Match` with the current ETag gives 304. HEAD answers the same status and headers without a body.
- ETag: size and modification time (strong; a rewritten file gets a new one). The body is read in chunks of
  CHUNK bytes from an open file, never loaded as a whole.

Callers pass a path taken from a directory listing or from a stored record, never one built from a request.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path

import anyio
from fastapi import Request
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

CHUNK = 256 * 1024
_SPEC = re.compile(r"\s*([0-9]{0,18})\s*-\s*([0-9]{0,18})\s*")   # ASCII digits; 18 fit any file size


@dataclass(frozen=True)
class FileState:
    path: Path
    size: int
    mtime_ns: int

    @classmethod
    def of(cls, path: Path) -> FileState:
        st = os.stat(path)
        return cls(Path(path), st.st_size, st.st_mtime_ns)

    @property
    def etag(self) -> str:
        return f'"{self.size:x}-{self.mtime_ns:x}"'

    @property
    def last_modified(self) -> str:
        return formatdate(self.mtime_ns / 1e9, usegmt=True)


class Unsatisfiable(Exception):
    pass


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) byte positions, inclusive; None to send the whole file; Unsatisfiable for a 416."""
    if not header:
        return None
    unit, _, specs = header.partition("=")
    if unit.strip().lower() != "bytes" or not specs.strip():
        return None
    parts = specs.split(",")
    ranges = []
    for part in parts:
        m = _SPEC.fullmatch(part)
        if not m or (not m[1] and not m[2]):
            return None                                  # invalid syntax: ignore the header
        if m[1]:
            first = int(m[1])
            last = int(m[2]) if m[2] else size - 1
            if m[2] and last < first:
                return None                              # invalid range-spec
            if first < size:
                ranges.append((first, min(last, size - 1)))
        else:
            suffix = int(m[2])
            if suffix > 0 and size > 0:
                ranges.append((max(0, size - suffix), size - 1))
    if len(parts) > 1:
        if not ranges:
            raise Unsatisfiable
        return None                                      # several ranges: the whole file (documented above)
    if not ranges:
        raise Unsatisfiable
    return ranges[0]


def _if_range_holds(value: str, state: FileState) -> bool:
    value = value.strip()
    if value.startswith(('"', "W/")):
        return value == state.etag                       # strong comparison; a weak tag never matches
    try:
        return int(parsedate_to_datetime(value).timestamp()) == int(state.mtime_ns // 1_000_000_000)
    except (TypeError, ValueError, IndexError, OverflowError):
        return False


def _none_match(value: str, state: FileState) -> bool:
    tags = [t.strip().removeprefix("W/") for t in value.split(",")]
    return "*" in tags or state.etag in tags


def open_file(path: Path):
    """The file object the body is read from (a seam for the tests, which count the bytes read)."""
    return open(path, "rb")


class FileRangeResponse(Response):
    """Streams `length` bytes of `path` from `start` (headers already final); HEAD sends the headers only."""

    def __init__(self, path: Path, start: int, length: int, status_code: int, headers: dict[str, str],
                 media_type: str, send_body: bool):
        super().__init__(content=None, status_code=status_code, headers=headers, media_type=media_type)
        self.path, self.start, self.length, self.send_body = path, start, length, send_body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
        if not self.send_body or self.length <= 0:
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            return
        f = await anyio.to_thread.run_sync(open_file, self.path)
        try:
            await anyio.to_thread.run_sync(f.seek, self.start)
            remaining = self.length
            while remaining > 0:
                chunk = await anyio.to_thread.run_sync(f.read, min(CHUNK, remaining))
                if not chunk:
                    break                                # the file shrank; the client sees a short body
                remaining -= len(chunk)
                await send({"type": "http.response.body", "body": chunk, "more_body": remaining > 0})
            if remaining > 0:
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            await anyio.to_thread.run_sync(f.close)


def _error(status: int, code: str, message: str, headers: dict[str, str]) -> Response:
    body = json.dumps({"error": {"code": code, "message": message, "details": {}}}).encode()
    return Response(body, status_code=status, media_type="application/json", headers=headers)


def serve_file(request: Request, path: Path, media_type: str, headers: dict[str, str] | None = None) -> Response:
    """The response to a GET or HEAD of `path` (chosen by the server), honouring Range, If-Range, If-None-Match."""
    state = FileState.of(path)
    common = {"Accept-Ranges": "bytes", "ETag": state.etag, "Last-Modified": state.last_modified,
              **(headers or {})}
    head = request.method == "HEAD"
    none_match = request.headers.get("if-none-match")
    if none_match and _none_match(none_match, state):
        return Response(status_code=304, headers=common)
    wanted = request.headers.get("range")
    if_range = request.headers.get("if-range")
    if wanted and if_range and not _if_range_holds(if_range, state):
        wanted = None
    try:
        span = parse_range(wanted, state.size)
    except Unsatisfiable:
        return _error(416, "range_not_satisfiable", f"The file has {state.size} bytes",
                      {**common, "Content-Range": f"bytes */{state.size}"})
    if span is None:
        return FileRangeResponse(path, 0, state.size, 200, {**common, "Content-Length": str(state.size)},
                                 media_type, not head)
    first, last = span
    length = last - first + 1
    return FileRangeResponse(path, first, length, 206,
                             {**common, "Content-Length": str(length),
                              "Content-Range": f"bytes {first}-{last}/{state.size}"},
                             media_type, not head)
