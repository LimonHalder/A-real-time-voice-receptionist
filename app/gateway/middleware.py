"""Pure-ASGI middleware (safe for SSE): request id, access log, security headers."""
import logging
import time
from uuid import uuid4

from starlette.datastructures import MutableHeaders

log = logging.getLogger("gateway")


class GatewayMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid, t0, status = uuid4().hex[:12], time.perf_counter(), 0

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = rid
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            log.info("%s %s -> %s %dms rid=%s", scope["method"], scope["path"], status,
                     (time.perf_counter() - t0) * 1000, rid)
