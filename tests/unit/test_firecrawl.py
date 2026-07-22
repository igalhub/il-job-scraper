import pytest
import respx
import httpx

from mcp.firecrawl import scrape_url, is_available


@pytest.mark.asyncio
async def test_returns_empty_when_no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    result = await scrape_url("https://example.com")
    assert result == ""


@pytest.mark.asyncio
async def test_returns_empty_when_api_key_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "")
    result = await scrape_url("https://example.com")
    assert result == ""


@pytest.mark.asyncio
@respx.mock
async def test_returns_markdown_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        return_value=httpx.Response(200, json={"data": {"markdown": "# Jobs\n- DevOps Engineer"}})
    )
    result = await scrape_url("https://example.com/careers")
    assert "DevOps Engineer" in result


@pytest.mark.asyncio
@respx.mock
async def test_returns_empty_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        return_value=httpx.Response(429, text="Rate limited")
    )
    result = await scrape_url("https://example.com/careers")
    assert result == ""


@pytest.mark.asyncio
@respx.mock
async def test_returns_empty_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        side_effect=httpx.TimeoutException("timed out")
    )
    result = await scrape_url("https://example.com/careers")
    assert result == ""


@pytest.mark.asyncio
@respx.mock
async def test_returns_empty_on_missing_markdown_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        return_value=httpx.Response(200, json={"data": {}})
    )
    result = await scrape_url("https://example.com/careers")
    assert result == ""


def test_is_available_false_when_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    assert is_available() is False


def test_is_available_true_when_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "some-key")
    assert is_available() is True


def test_is_available_true_even_for_known_placeholder_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """ILS-036 audit finding: is_available() only checks truthiness (bool(os.getenv(...))),
    so an unedited .env.example placeholder still reads as "configured" — the exact shape
    of the ILS-033 root cause. This is a known, accepted gap pending a decision on a shared
    placeholder-detection helper (see ILS-036's Background item 4) — this test pins the
    current behavior explicitly so a future fix is a deliberate, visible diff here, not a
    silent behavior change slipping through unnoticed."""
    monkeypatch.setenv("FIRECRAWL_API_KEY", "your_key_here")
    assert is_available() is True
