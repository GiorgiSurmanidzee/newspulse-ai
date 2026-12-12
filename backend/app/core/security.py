"""Security helpers: admin token check, security headers, rate limiter."""

import secrets

from fastapi import Header, HTTPException, Request
from slowapi import Limiter
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
_logged_source: set[str] = set()


def client_ip(request: Request) -> str:
    """Rate-limit key: the client address as seen by our own edge proxy.

    The LEFTMOST X-Forwarded-For entry is whatever the client sent, so it can be
    spoofed to get a fresh rate-limit bucket on every request. Use, in order:
    1. CF-Connecting-IP: set (and overwritten) by Cloudflare in front of Render;
    2. the RIGHTMOST X-Forwarded-For hop: appended by the last proxy before us;
    3. the TCP peer address.
    """
    source, ip = "peer", request.client.host if request.client else "unknown"
    if cf := request.headers.get("cf-connecting-ip"):
        source, ip = "cf-connecting-ip", cf.strip()
    elif xff := request.headers.get("x-forwarded-for"):
        source, ip = "x-forwarded-for-last", xff.split(",")[-1].strip()
    if source not in _logged_source:  # once per source type, never the address itself
        _logged_source.add(source)
        log.info("rate_limit.key_source", source=source)
    return ip[:64]


limiter = Limiter(key_func=client_ip, default_limits=[get_settings().rate_limit_default])


async def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if not settings.admin_enabled:
        # Indistinguishable from a missing route: don't advertise disabled admin features.
        raise HTTPException(status_code=404, detail="Not found")
    expected = settings.admin_token.get_secret_value() if settings.admin_token else ""
    # Constant-time comparison prevents timing attacks on the token.
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
        if not request.url.path.startswith(("/docs", "/redoc")):
            # JSON API: nothing should ever be rendered or executed from responses.
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        if (
            request.method == "GET"
            and request.url.path.startswith("/api/")
            and response.status_code == 200
        ):
            response.headers.setdefault("Cache-Control", "public, max-age=60")
        return response
