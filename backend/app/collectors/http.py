"""Polite, resilient HTTP client shared by all collectors.

Responsibilities:
- host allowlist (SSRF guard: collectors can only reach configured news sites)
- robots.txt compliance (cached per host)
- per-host rate limiting (minimum interval between requests)
- bounded retries with exponential backoff + jitter (tenacity)
- timeouts on every request
"""

import asyncio
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core.logging import get_logger

log = get_logger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml", "xml", "rss", "atom", "text/plain")


class DisallowedURLError(Exception):
    """Raised when a URL is outside the allowlist or blocked by robots.txt."""


class UnexpectedResponseError(Exception):
    """Wrong content type or an oversized body: never parsed."""


class RetryableHTTPError(Exception):
    def __init__(self, status_code: int, url: str):
        super().__init__(f"HTTP {status_code} for {url}")
        self.status_code = status_code


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, RetryableHTTPError | httpx.TransportError)


class HttpClient:
    def __init__(
        self,
        allowed_hosts: set[str],
        user_agent: str,
        timeout: float = 20.0,
        min_interval: float = 1.0,
        max_attempts: int = 3,
        max_concurrency: int = 6,
        transport: httpx.AsyncBaseTransport | None = None,
        respect_robots: bool = True,
    ) -> None:
        self.allowed_hosts = {h.lower().removeprefix("www.") for h in allowed_hosts}
        self.user_agent = user_agent
        self.min_interval = min_interval
        self.max_attempts = max_attempts
        self.respect_robots = respect_robots
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": user_agent, "Accept-Language": "ka,en;q=0.8"},
            # Redirects are followed manually so every hop is checked against the
            # allowlist BEFORE it is requested (SSRF guard).
            follow_redirects=False,
            transport=transport,
        )
        self._global = asyncio.Semaphore(max_concurrency)
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}

    async def __aenter__(self) -> "HttpClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    # -- guards -------------------------------------------------------------
    def _host(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise DisallowedURLError(f"Unsupported URL: {url}")
        host = parts.hostname.lower().removeprefix("www.")
        if host not in self.allowed_hosts:
            raise DisallowedURLError(f"Host not in allowlist: {host}")
        return host

    async def _robots_allows(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        key = f"{parts.scheme}://{parts.netloc}"
        if key not in self._robots:
            parser: RobotFileParser | None = RobotFileParser()
            try:
                resp = await self._fetch(f"{key}/robots.txt")
                if resp.status_code == 200 and "text/plain" in resp.headers.get("content-type", ""):
                    parser.parse(resp.text.splitlines())
                elif resp.status_code in (401, 403):
                    parser.disallow_all = True
                else:
                    parser = None  # no robots.txt => allowed
            except (httpx.HTTPError, DisallowedURLError, UnexpectedResponseError):
                parser = None
            self._robots[key] = parser
        parser = self._robots[key]
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    async def _throttle(self, host: str) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            elapsed = time.monotonic() - self._last_request.get(host, 0.0)
            if elapsed < self.min_interval:
                await asyncio.sleep(self.min_interval - elapsed)
            self._last_request[host] = time.monotonic()

    # -- public API ---------------------------------------------------------
    async def get(self, url: str) -> httpx.Response:
        host = self._host(url)
        if not await self._robots_allows(url):
            raise DisallowedURLError(f"Blocked by robots.txt: {url}")

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential_jitter(initial=1, max=10),
            retry=retry_if_exception(_is_retryable),
            reraise=True,
        ):
            with attempt:
                async with self._global:
                    await self._throttle(host)
                    resp = await self._fetch(url)
                if resp.status_code in RETRYABLE_STATUS:
                    raise RetryableHTTPError(resp.status_code, url)
                resp.raise_for_status()
                _check_content_type(resp)
                return resp
        raise AssertionError("unreachable")  # pragma: no cover

    async def _fetch(self, url: str, max_redirects: int = 5) -> httpx.Response:
        """GET with manually followed redirects (each hop allowlisted first) and a
        streamed body that is abandoned as soon as it exceeds MAX_RESPONSE_BYTES."""
        for _ in range(max_redirects + 1):
            self._host(url)
            async with self._client.stream("GET", url) as resp:
                if resp.is_redirect and "location" in resp.headers:
                    url = str(resp.url.join(resp.headers["location"]))
                    continue
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
                    raise UnexpectedResponseError(f"Response too large for {url}")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise UnexpectedResponseError(f"Response too large for {url}")
            # The body is already decompressed: drop encoding/length headers so httpx
            # does not try to decode it a second time.
            headers = [
                (k, v)
                for k, v in resp.headers.multi_items()
                if k.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
            ]
            return httpx.Response(
                status_code=resp.status_code,
                headers=headers,
                content=bytes(body),
                request=resp.request,
            )
        raise UnexpectedResponseError(f"Too many redirects for {url}")

    async def get_text(self, url: str) -> str:
        resp = await self.get(url)
        return resp.text


def _check_content_type(resp: httpx.Response) -> None:
    content_type = resp.headers.get("content-type", "").lower()
    if content_type and not any(t in content_type for t in ALLOWED_CONTENT_TYPES):
        raise UnexpectedResponseError(f"Unexpected content type {content_type!r} for {resp.url}")
