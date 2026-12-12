"""HttpClient contracts: allowlist, robots.txt, retries, content checks.
External requests are mocked with httpx.MockTransport (no network)."""

import httpx
import pytest

from app.collectors.http import (
    MAX_RESPONSE_BYTES,
    DisallowedURLError,
    HttpClient,
    UnexpectedResponseError,
)

ROBOTS = "User-agent: *\nDisallow: /private\n"


def make_client(handler, **kwargs) -> HttpClient:
    return HttpClient(
        {"example.ge"},
        "TestBot/1.0",
        min_interval=0,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def html(body="<html></html>", status=200):
    return httpx.Response(status, text=body, headers={"content-type": "text/html; charset=utf-8"})


def robots_or(handler):
    def inner(request: httpx.Request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS, headers={"content-type": "text/plain"})
        return handler(request)

    return inner


async def test_rejects_hosts_outside_allowlist():
    async with make_client(lambda r: html()) as client:
        with pytest.raises(DisallowedURLError):
            await client.get("https://evil.example.com/")
        with pytest.raises(DisallowedURLError):
            await client.get("file:///etc/passwd")


async def test_www_prefix_is_allowed():
    async with make_client(robots_or(lambda r: html("ok"))) as client:
        resp = await client.get("https://www.example.ge/news")
        assert resp.text == "ok"


async def test_respects_robots_disallow():
    async with make_client(robots_or(lambda r: html())) as client:
        with pytest.raises(DisallowedURLError, match="robots"):
            await client.get("https://example.ge/private/page")


async def test_retries_on_503_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return html(status=503) if calls["n"] < 3 else html("finally")

    async with make_client(robots_or(handler)) as client:
        client_retry_wait_zero(monkeypatch)
        resp = await client.get("https://example.ge/news")
    assert resp.text == "finally"
    assert calls["n"] == 3


async def test_does_not_retry_404(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return html(status=404)

    async with make_client(robots_or(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get("https://example.ge/missing")
    assert calls["n"] == 1


async def test_gives_up_after_max_attempts(monkeypatch):
    client_retry_wait_zero(monkeypatch)
    async with make_client(robots_or(lambda r: html(status=500)), max_attempts=2) as client:
        with pytest.raises(Exception, match="HTTP 500"):
            await client.get("https://example.ge/broken")


async def test_rejects_unexpected_content_type():
    def handler(request):
        return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})

    async with make_client(robots_or(handler)) as client:
        with pytest.raises(UnexpectedResponseError):
            await client.get("https://example.ge/file.pdf")


async def test_rejects_oversized_body():
    def handler(request):
        return httpx.Response(
            200, content=b"x" * (MAX_RESPONSE_BYTES + 1), headers={"content-type": "text/html"}
        )

    async with make_client(robots_or(handler)) as client:
        with pytest.raises(UnexpectedResponseError):
            await client.get("https://example.ge/huge")


async def test_redirect_outside_allowlist_is_rejected():
    def handler(request):
        if request.url.host == "example.ge":
            return httpx.Response(302, headers={"location": "https://evil.example.com/"})
        return html()

    async with make_client(robots_or(handler), respect_robots=False) as client:
        with pytest.raises(DisallowedURLError):
            await client.get("https://example.ge/redirect")


def client_retry_wait_zero(monkeypatch):
    """Make tenacity's backoff instant so tests stay fast."""
    import app.collectors.http as http_module

    monkeypatch.setattr(http_module, "wait_exponential_jitter", lambda **_: lambda _state: 0)


async def test_redirect_to_foreign_host_is_never_requested():
    requested: list[str] = []

    def handler(request: httpx.Request):
        requested.append(str(request.url))
        if request.url.host == "example.ge" and request.url.path == "/go":
            return httpx.Response(
                302, headers={"location": "http://169.254.169.254/latest/meta-data"}
            )
        return html()

    async with make_client(robots_or(handler)) as client:
        with pytest.raises(DisallowedURLError):
            await client.get("https://example.ge/go")
    assert not any("169.254" in u for u in requested)


async def test_same_site_redirect_is_followed():
    def handler(request: httpx.Request):
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return html("<p>moved</p>")

    async with make_client(robots_or(handler)) as client:
        resp = await client.get("https://example.ge/old")
    assert resp.text == "<p>moved</p>"
    assert str(resp.url) == "https://example.ge/new"


async def test_gzip_body_is_decoded_once():
    import gzip

    body = "<p>ქართული ტექსტი</p>".encode()

    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"content-type": "text/html; charset=utf-8", "content-encoding": "gzip"},
        )

    async with make_client(robots_or(handler)) as client:
        assert await client.get_text("https://example.ge/a") == body.decode()


async def test_streamed_body_over_limit_is_abandoned():
    def handler(request: httpx.Request):
        # No content-length: the limit must be enforced while streaming.
        async def chunks():
            for _ in range(MAX_RESPONSE_BYTES // 65536 + 2):
                yield b"x" * 65536

        return httpx.Response(200, content=chunks(), headers={"content-type": "text/html"})

    async with make_client(robots_or(handler)) as client:
        with pytest.raises(UnexpectedResponseError):
            await client.get("https://example.ge/huge")
