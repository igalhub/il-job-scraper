import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import scrapers.playwright_scraper as ps_module
from scrapers.playwright_scraper import (
    MAX_PAGES,
    _get_semaphore,
    close_browser,
    scrape_with_playwright,
)


@pytest.fixture(autouse=True)
def reset_browser_state():
    """Reset global browser state before each test."""
    ps_module._browser = None
    ps_module._playwright_ctx = None
    ps_module._page_semaphore = None
    yield
    ps_module._browser = None
    ps_module._playwright_ctx = None
    ps_module._page_semaphore = None


@pytest.mark.asyncio
async def test_scrape_returns_html_on_success() -> None:
    mock_page = AsyncMock()
    mock_page.content = AsyncMock(return_value="<html><body>Jobs here</body></html>")
    mock_page.goto = AsyncMock()
    mock_page.set_extra_http_headers = AsyncMock()
    mock_page.close = AsyncMock()

    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    with patch("scrapers.playwright_scraper.get_browser", return_value=mock_browser):
        result = await scrape_with_playwright("https://example.com/careers")

    assert "Jobs here" in result


@pytest.mark.asyncio
async def test_scrape_returns_empty_on_exception() -> None:
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(side_effect=Exception("browser crashed"))

    with patch("scrapers.playwright_scraper.get_browser", return_value=mock_browser):
        result = await scrape_with_playwright("https://example.com/careers")

    assert result == ""


@pytest.mark.asyncio
async def test_scrape_with_wait_selector_continues_on_timeout() -> None:
    """If wait_selector times out, scrape_with_playwright still returns HTML."""
    mock_page = AsyncMock()
    mock_page.content = AsyncMock(return_value="<html><body>Partial content</body></html>")
    mock_page.goto = AsyncMock()
    mock_page.set_extra_http_headers = AsyncMock()
    mock_page.close = AsyncMock()
    # Selector wait raises — should not propagate
    mock_page.wait_for_selector = AsyncMock(side_effect=Exception("Timeout waiting for selector"))

    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    with patch("scrapers.playwright_scraper.get_browser", return_value=mock_browser):
        result = await scrape_with_playwright(
            "https://example.com/careers", wait_selector=".job-list"
        )

    assert "Partial content" in result


@pytest.mark.asyncio
async def test_semaphore_limits_concurrent_pages() -> None:
    sem = _get_semaphore()
    assert sem._value == MAX_PAGES  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_close_browser_when_none_does_not_raise() -> None:
    ps_module._browser = None
    ps_module._playwright_ctx = None
    await close_browser()  # must not raise


@pytest.mark.asyncio
async def test_get_browser_reuses_instance() -> None:
    mock_browser = AsyncMock()
    ps_module._browser = mock_browser
    result = await ps_module.get_browser()
    assert result is mock_browser
