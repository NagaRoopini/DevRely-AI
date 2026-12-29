"""Bounded public demonstration: no generation, model calls or code execution."""
import re
import time
from collections import deque
from starlette.responses import JSONResponse

EXECUTION = re.compile(r"^/api/projects/[^/]+/(?:run|test-fix|sandbox-test|runtime-fix|preview)/?$")
MAX_BODY = 600_000


class DemoGuard:
    def __init__(self, app):
        self.app = app
        self.requests = {name: deque() for name in ("auth", "read", "write")}
        self.limits = {"auth": 30, "read": 900, "write": 100}

    def limited(self, key):
        now = time.monotonic()
        bucket = self.requests[key]
        while bucket and bucket[0] <= now - 60:
            bucket.popleft()
        if len(bucket) >= self.limits[key]:
            return True
        bucket.append(now)
        return False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "").rstrip("/") or "/"
        method = scope.get("method", "GET").upper()
        api = path == "/api" or path.startswith("/api/")

        async def reject(status, message):
            await JSONResponse({"detail": message}, status_code=status,
                                headers={"Cache-Control": "no-store"})(scope, receive, send)

        if path in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}:
            return await reject(404, "Not found")
        if api and ((method not in {"GET", "HEAD", "OPTIONS"} and EXECUTION.fullmatch(path))
                    or path == "/api/account/check-provider"):
            return await reject(403, "AI generation and code execution are available only in the local edition.")
        if api:
            category = "auth" if path.startswith("/api/auth/") and method == "POST" else "read" if method in {"GET", "HEAD", "OPTIONS"} else "write"
            if self.limited(category):
                return await reject(429, "Public demo limit reached. Please try again in a minute.")
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                chunks = []
                size = 0
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    size += len(chunk)
                    if size > MAX_BODY:
                        return await reject(413, "Request exceeds the public demo size limit.")
                    chunks.append(chunk)
                    if not message.get("more_body", False):
                        break
                first = True
                original = receive

                async def replay():
                    nonlocal first
                    if first:
                        first = False
                        return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
                    return await original()
                receive = replay

        async def safe_send(message):
            if message["type"] == "http.response.start":
                headers = [(k,v) for k,v in message.get("headers", []) if not (api and k.lower() == b"cache-control")]
                headers.extend([(b"x-content-type-options", b"nosniff"),
                                (b"referrer-policy", b"no-referrer"),
                                (b"x-frame-options", b"DENY"),
                                (b"permissions-policy", b"camera=(), microphone=(), geolocation=()")])
                if api:
                    headers.append((b"cache-control",b"no-store"))
                message = dict(message, headers=headers)
            await send(message)
        return await self.app(scope, receive, safe_send)
