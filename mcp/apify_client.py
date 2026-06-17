import asyncio
import logging
import os

import httpx

logger = logging.getLogger(__name__)

APIFY_BASE_URL = "https://api.apify.com/v2"
LINKEDIN_ACTOR_ID = "curious_coder~linkedin-jobs-scraper"


class ApifyError(Exception):
    pass


async def _call_actor(
    token: str,
    actor_id: str,
    run_input: dict,
    timeout: int = 30,
) -> list[dict]:
    """Synchronously run an Apify Actor and return the dataset items."""
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(timeout=timeout) as client:
        run_resp = await client.post(
            f"{APIFY_BASE_URL}/acts/{actor_id}/run-sync-get-dataset-items",
            headers=headers,
            json=run_input,
        )
        run_resp.raise_for_status()
        return run_resp.json()


async def run_linkedin_jobs(
    keyword: str,
    location: str = "Israel",
    max_results: int = 25,
    timeout: int = 30,
) -> list[dict]:
    """
    Run the Apify LinkedIn Jobs Scraper Actor for one role keyword.
    Retries once after 30s on Actor error.
    Raises ApifyError on second failure.
    """
    token = os.getenv("APIFY_TOKEN")
    if not token:
        raise ApifyError("APIFY_TOKEN is not set")

    run_input = {
        "searchTerms": [keyword],
        "location": location,
        "maxItems": max_results,
        "contractType": "all",
        "workType": "all",
    }

    for attempt in range(2):
        try:
            items = await _call_actor(token, LINKEDIN_ACTOR_ID, run_input, timeout=timeout)
            logger.info("[apify] LinkedIn query '%s' returned %d results", keyword, len(items))
            return items
        except httpx.TimeoutException as e:
            if attempt == 0:
                logger.warning("[apify] Timeout on '%s', retrying in 30s: %s", keyword, e)
                await asyncio.sleep(30)
            else:
                raise ApifyError(f"Timeout after retry for keyword '{keyword}': {e}") from e
        except httpx.HTTPStatusError as e:
            if attempt == 0:
                logger.warning(
                    "[apify] HTTP %s on '%s', retrying in 30s: %s",
                    e.response.status_code, keyword, e,
                )
                await asyncio.sleep(30)
            else:
                raise ApifyError(
                    f"HTTP {e.response.status_code} after retry for keyword '{keyword}': {e}"
                ) from e
        except httpx.RequestError as e:
            if attempt == 0:
                logger.warning("[apify] Request error on '%s', retrying in 30s: %s", keyword, e)
                await asyncio.sleep(30)
            else:
                raise ApifyError(f"Request error after retry for keyword '{keyword}': {e}") from e

    raise ApifyError(f"run_linkedin_jobs exhausted retries for keyword '{keyword}'")


async def run_linkedin_jobs_by_url(
    search_url: str,
    max_results: int = 25,
    timeout: int = 300,
) -> list[dict]:
    """
    Run the Apify LinkedIn Jobs Scraper Actor using a pre-built search URL.
    Location is baked into the URL (bypasses the broken geoid filter, April 2026).
    urls must be plain strings (not objects); actor field name is 'urls' not 'searchUrls'.
    Timeout is 300s — LinkedIn scraping takes 2-3 min per query.
    Retries once after 30s on Actor error. Raises ApifyError on second failure.
    """
    token = os.getenv("APIFY_TOKEN")
    if not token:
        raise ApifyError("APIFY_TOKEN is not set")

    run_input = {
        "urls": [search_url],
        "maxJobs": max_results,
    }

    for attempt in range(2):
        try:
            items = await _call_actor(token, LINKEDIN_ACTOR_ID, run_input, timeout=timeout)
            logger.info("[apify] URL query returned %d results", len(items))
            return items
        except httpx.TimeoutException as e:
            if attempt == 0:
                logger.warning("[apify] Timeout on URL query, retrying in 30s: %s", e)
                await asyncio.sleep(30)
            else:
                raise ApifyError(f"Timeout after retry for URL query: {e}") from e
        except httpx.HTTPStatusError as e:
            if attempt == 0:
                logger.warning(
                    "[apify] HTTP %s on URL query, retrying in 30s: %s",
                    e.response.status_code, e,
                )
                await asyncio.sleep(30)
            else:
                raise ApifyError(
                    f"HTTP {e.response.status_code} after retry for URL query: {e}"
                ) from e
        except httpx.RequestError as e:
            if attempt == 0:
                logger.warning("[apify] Request error on URL query, retrying in 30s: %s", e)
                await asyncio.sleep(30)
            else:
                raise ApifyError(f"Request error after retry for URL query: {e}") from e

    raise ApifyError("run_linkedin_jobs_by_url exhausted retries")


async def validate_token(token: str, timeout: int = 10) -> bool:
    """Return True if the Apify token is valid."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                f"{APIFY_BASE_URL}/users/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            return resp.status_code == 200
    except httpx.RequestError:
        return False
