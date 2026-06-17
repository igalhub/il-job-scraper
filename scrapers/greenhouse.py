"""
Greenhouse JSON API scraper.
Public API — no authentication required.
URL: https://boards-api.greenhouse.io/v1/boards/{slug}/jobs
Returns structured JSON — no HTML parsing needed.
"""
import logging
from datetime import datetime, timezone

import httpx

from config.loader import get_role_keywords
from scrapers.utils import is_hebrew_title
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE = "greenhouse"
GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
ISRAEL_KEYWORDS = {"israel", "tel aviv", "herzliya", "ramat gan", "petah tikva",
                   "ra'anana", "haifa", "beer sheva", "netanya", "rehovot", "remote"}


def _is_israel_location(location: str) -> bool:
    loc = location.lower()
    return any(kw in loc for kw in ISRAEL_KEYWORDS)


def _matches_role_keywords(title: str, keywords: list[str]) -> bool:
    title_lower = title.lower()
    return any(kw.lower() in title_lower for kw in keywords)


async def scrape(
    company_name: str,
    slug: str,
    timeout: int = 30,
) -> list[JobPosting]:
    """
    Fetch all jobs from the Greenhouse public API for a company.
    Filters client-side: Israel location + role keyword match.
    Returns [] on any error — never raises.
    """
    url = GREENHOUSE_API.format(slug=slug)
    print(f"[Greenhouse] Scraping {company_name} ({slug})...")
    scraped_at = datetime.now(timezone.utc)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, follow_redirects=True)
            if resp.status_code == 404:
                logger.warning("[greenhouse] 404 for %s (slug: %s)", company_name, slug)
                return []
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as e:
        logger.error("[greenhouse] HTTP %s for %s: %s", e.response.status_code, company_name, e)
        return []
    except httpx.TimeoutException as e:
        logger.error("[greenhouse] Timeout for %s: %s", company_name, e)
        return []
    except httpx.RequestError as e:
        logger.error("[greenhouse] Request error for %s: %s", company_name, e)
        return []

    all_keywords = [kw for kws in get_role_keywords().values() for kw in kws]
    jobs: list[JobPosting] = []

    for item in data.get("jobs", []):
        try:
            title = item.get("title", "").strip()
            if not title or is_hebrew_title(title):
                continue
            if not _matches_role_keywords(title, all_keywords):
                continue

            location = item.get("location", {}).get("name", "")
            if not _is_israel_location(location):
                continue

            job_url = item.get("absolute_url", "").strip()
            if not job_url:
                continue

            jobs.append(JobPosting(
                company_name=company_name,
                title=title,
                location_raw=location,
                job_url=job_url,
                source=SOURCE,
                posted_date=scraped_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            ))
        except Exception as e:
            logger.warning("[greenhouse] Parse error for %s item: %s", company_name, e)
            continue

    logger.info("[greenhouse] %s → %d jobs", company_name, len(jobs))
    return jobs


async def verify_slug(slug: str, timeout: int = 10) -> bool:
    """Return True if the Greenhouse API returns HTTP 200 for this slug."""
    url = GREENHOUSE_API.format(slug=slug)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, follow_redirects=True)
            return resp.status_code == 200
    except (httpx.RequestError, httpx.HTTPStatusError):
        return False
