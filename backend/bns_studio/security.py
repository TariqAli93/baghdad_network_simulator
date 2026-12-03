"""Request guard for a local API that starts processes and writes files.

- Host header: only loopback names are served (DNS rebinding: a hostile page that resolves its own
  name to 127.0.0.1 still sends its own name as Host).
- State-changing requests (POST, PUT, PATCH, DELETE) need the session token in the X-CSRF-Token
  header, an Origin of this server when the browser sends one, and no cross-site Sec-Fetch-Site. A
  custom header cannot be sent cross-origin without a CORS preflight, and no CORS is granted.
- Security headers on every response; the content security policy allows only this origin (MapLibre
  needs blob: workers, Vuetify inline styles; the explicitly enabled world map uses OpenFreeMap tiles).

A pure ASGI middleware, so streamed responses (SSE, file ranges) pass through unbuffered.
"""

from __future__ import annotations

import json
import secrets

from bns_studio.settings import Settings

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = b"x-csrf-token"

CSP = ("default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; child-src 'self' blob:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' blob: https://tiles.openfreemap.org; "
       "font-src 'self' data:; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"content-security-policy", CSP.encode()),
]


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _host_name(host: str) -> str:
    if host.startswith("["):                       # [::1]:8600
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class Guard:
    def __init__(self, app, settings: Settings, token: str):
        self.app, self.settings, self.token = app, settings, token

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        host = headers.get(b"host", b"").decode("latin-1")
        if _host_name(host) not in self.settings.allowed_hosts:
            return await _refuse(send, 421, "host_not_allowed", "This server answers only on its loopback address")
        length = headers.get(b"content-length", b"")
        if length and (not length.isdigit() or int(length) > self.settings.max_upload_bytes):
            return await _refuse(send, 413, "too_large", "The request body is larger than the studio accepts")
        if scope["type"] == "http" and scope["method"] in UNSAFE:
            origin = headers.get(b"origin", b"").decode("latin-1")
            if origin and origin not in self.settings.allowed_origins:
                return await _refuse(send, 403, "origin_not_allowed", "Cross-origin requests are refused")
            if headers.get(b"sec-fetch-site", b"") == b"cross-site":
                return await _refuse(send, 403, "cross_site", "Cross-site requests are refused")
            if not secrets.compare_digest(headers.get(CSRF_HEADER, b"").decode("latin-1"), self.token):
                return await _refuse(send, 403, "csrf_token", "Missing or wrong X-CSRF-Token header")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                present = {k.lower() for k, _ in message["headers"]}
                message["headers"] = list(message["headers"]) + [(k, v) for k, v in HEADERS if k not in present]
            await send(message)

        limit, received = self.settings.max_upload_bytes, 0

        async def receive_limited():
            # bodies without a Content-Length (chunked) are counted as they arrive
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise ValueError("request body over the studio's limit")
            return message

        await self.app(scope, receive_limited, send_with_headers)


async def _refuse(send, status: int, code: str, message: str):
    body = json.dumps({"error": {"code": code, "message": message, "details": {}}}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
                + HEADERS})
    await send({"type": "http.response.body", "body": body})
