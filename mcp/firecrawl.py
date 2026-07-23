import logging
import os

import httpx

from config.validation import is_placeholder_value

logger = logging.getLogger(__name__)

FIRECRAWL_API_URL = "https://api.firecrawl.dev/v1/scrape"


class FirecrawlError(Exception):
    pass


def is_available() -> bool:
    return not is_placeholder_value(os.getenv("FIRECRAWL_API_KEY"))


async def scrape_url(url: str, timeout: int = 30) -> str:
    """
    Scrape a URL via Firecrawl and return Markdown content.
    Returns empty string if FIRECRAWL_API_KEY is not set or on any failure.
    Never raises — all errors are logged and suppressed.
    """
    api_key = os.getenv("FIRECRAWL_API_KEY")
    if not api_key:
        return ""

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                FIRECRAWL_API_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"url": url, "formats": ["markdown"]},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("data", {}).get("markdown", "")
    except httpx.TimeoutException as e:
        logger.error("[firecrawl] Timeout scraping %s: %s", url, e)
        return ""
    except httpx.HTTPStatusError as e:
        logger.error("[firecrawl] HTTP %s scraping %s: %s", e.response.status_code, url, e)
        return ""
    except httpx.RequestError as e:
        logger.error("[firecrawl] Request error scraping %s: %s", url, e)
        return ""
    except (KeyError, ValueError) as e:
        logger.error("[firecrawl] Response parse error for %s: %s", url, e)
        return ""
