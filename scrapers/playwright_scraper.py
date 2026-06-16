import asyncio
import logging

logger = logging.getLogger(__name__)

# Shared state for one browser instance per run
_browser = None
_playwright_ctx = None
_page_semaphore: asyncio.Semaphore | None = None

MAX_PAGES = 5


def _get_semaphore() -> asyncio.Semaphore:
    global _page_semaphore
    if _page_semaphore is None:
        _page_semaphore = asyncio.Semaphore(MAX_PAGES)
    return _page_semaphore


async def get_browser():
    """
    Return the shared Chromium browser instance, launching it if necessary.
    Call close_browser() at the end of a run to clean up.
    """
    global _browser, _playwright_ctx
    if _browser is not None:
        return _browser
    from playwright.async_api import async_playwright
    _playwright_ctx = await async_playwright().start()
    _browser = await _playwright_ctx.chromium.launch(headless=True)
    logger.info("[playwright] Browser launched")
    return _browser


async def close_browser() -> None:
    """Close the shared Playwright browser and context. Call once at end of run."""
    global _browser, _playwright_ctx
    if _browser is not None:
        try:
            await _browser.close()
        except Exception as e:
            logger.warning("[playwright] Error closing browser: %s", e)
        _browser = None
    if _playwright_ctx is not None:
        try:
            await _playwright_ctx.stop()
        except Exception as e:
            logger.warning("[playwright] Error stopping playwright context: %s", e)
        _playwright_ctx = None
    logger.info("[playwright] Browser closed")


async def scrape_with_playwright(
    url: str,
    wait_selector: str | None = None,
    timeout: int = 30,
) -> str:
    """
    Navigate to `url` using the shared Chromium browser.
    Waits for `wait_selector` if provided, else waits 3s for JS render.
    Caps concurrent pages at MAX_PAGES via asyncio.Semaphore.
    Returns full page HTML, or empty string on any error.
    """
    sem = _get_semaphore()
    async with sem:
        browser = await get_browser()
        page = None
        try:
            page = await browser.new_page()
            await page.set_extra_http_headers({
                "Accept-Language": "en-US,en;q=0.9",
            })
            await page.goto(url, timeout=timeout * 1000, wait_until="domcontentloaded")
            if wait_selector:
                try:
                    await page.wait_for_selector(wait_selector, timeout=5000)
                except Exception:
                    # Selector didn't appear — still return whatever loaded
                    pass
            else:
                await asyncio.sleep(3)
            html = await page.content()
            return html
        except Exception as e:
            logger.error("[playwright] Failed to scrape %s: %s: %s", url, type(e).__name__, e)
            return ""
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:
                    pass
