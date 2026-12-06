"""Per-client request limits and cache headers for a publicly hosted API.

The limiter is in memory, so it is per process: fine for one instance, and a
rough guard (not an exact one) if the host runs several.
"""
from __future__ import annotations

import json
import time
from collections import deque

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from marketlens.config import get_settings

WINDOW_SECONDS = 60
MAX_TRACKED_KEYS = 10_000

# Endpoints that call SEC's servers (or compute a past-date screen) cost far more than
# a database read, so they get their own, much smaller allowance.
SEC_PREFIXES = ("/report/", "/analysis/", "/fundamentals/", "/companies/")
UNLIMITED_PATHS = {"/health"}
# Read-only, slow-changing endpoints that browsers and CDNs may keep briefly.
CACHEABLE = ("/stats", "/industries")
CACHE_CONTROL = b"public, max-age=300"


def is_expensive(path: str, query: bytes) -> bool:
    if path.startswith(SEC_PREFIXES):
        return True
    return path == "/screen" and b"as_of=" in query


def client_key(scope: Scope, hops: int) -> str:
    """The caller's address. Behind a proxy the real client is the Nth address from
    the right of X-Forwarded-For (anything further left is client-supplied)."""
    if hops > 0:
        for name, value in scope["headers"]:
            if name == b"x-forwarded-for":
                parts = [p.strip() for p in value.decode("latin-1").split(",") if p.strip()]
                if len(parts) >= hops:
                    return parts[-hops]
    client = scope.get("client")
    return client[0] if client else "unknown"


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.hits: dict[tuple[str, bool], deque[float]] = {}

    def reset(self) -> None:
        self.hits.clear()

    def _allow(self, key: tuple[str, bool], limit: int, now: float) -> int:
        """0 if the request is allowed, else the seconds until it would be."""
        window = self.hits.setdefault(key, deque())
        while window and window[0] <= now - WINDOW_SECONDS:
            window.popleft()
        if len(window) >= limit:
            return max(1, int(window[0] + WINDOW_SECONDS - now) + 1)
        window.append(now)
        return 0

    def _prune(self, now: float) -> None:
        if len(self.hits) <= MAX_TRACKED_KEYS:
            return
        for key in [k for k, w in self.hits.items() if not w or w[-1] <= now - WINDOW_SECONDS]:
            del self.hits[key]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] == "OPTIONS" or scope["path"] in UNLIMITED_PATHS:
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        path = scope["path"]
        expensive = is_expensive(path, scope.get("query_string", b""))
        limit = settings.rate_limit_expensive_per_minute if expensive else settings.rate_limit_per_minute

        if limit > 0:
            now = time.monotonic()
            self._prune(now)
            wait = self._allow((client_key(scope, settings.trusted_proxy_hops), expensive), limit, now)
            if wait:
                body = json.dumps({"detail": "Too many requests. Please slow down and try again shortly."}).encode()
                await send({"type": "http.response.start", "status": 429, "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"retry-after", str(wait).encode()),
                ]})
                await send({"type": "http.response.body", "body": body})
                return

        if not path.startswith(CACHEABLE):
            await self.app(scope, receive, send)
            return

        async def send_with_cache(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == 200:
                message["headers"] = [*message.get("headers", []), (b"cache-control", CACHE_CONTROL)]
            await send(message)

        await self.app(scope, receive, send_with_cache)
