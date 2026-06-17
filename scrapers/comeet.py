import asyncio
import logging
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup

from scrapers.utils import is_hebrew_title
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE = "comeet"


def _comeet_url(slug: str) -> str:
    # comeet.co subdomains are retired; current format is www.comeet.com/jobs/{slug}
    return f"https://www.comeet.com/jobs/{slug}"


async def scrape(
    company_name: str,
    slug: str,
    timeout: int = 30,
) -> list[JobPosting]:
    """
    Scrape a Comeet-hosted careers page for a given company.
    Returns [] on 404 or any error — never raises.
    """
    url = _comeet_url(slug)
    print(f"[Comeet] Scraping {company_name} ({slug})...")
    scraped_at = datetime.now(timezone.utc)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, follow_redirects=True)
            if resp.status_code == 404:
                logger.warning("[comeet] 404 for %s (slug: %s)", company_name, slug)
                return []
            resp.raise_for_status()
            html = resp.text
    except httpx.HTTPStatusError as e:
        logger.error("[comeet] HTTP %s for %s: %s", e.response.status_code, company_name, e)
        return []
    except httpx.TimeoutException as e:
        logger.error("[comeet] Timeout for %s: %s", company_name, e)
        return []
    except httpx.RequestError as e:
        logger.error("[comeet] Request error for %s: %s", company_name, e)
        return []

    return _parse_jobs(html, company_name, url, scraped_at)


def _parse_jobs(
    html: str,
    company_name: str,
    base_url: str,
    scraped_at: datetime,
) -> list[JobPosting]:
    soup = BeautifulSoup(html, "lxml")
    jobs: list[JobPosting] = []

    # TODO: verify selector — Comeet job listing HTML structure needs manual inspection
    items = soup.select("div.position, li.position, a.position-link, div.job-position")

    for item in items:
        try:
            # TODO: verify selector — Comeet title element
            title_el = item.select_one("span.position-title, h2, h3, div.position-name")
            if not title_el:
                title_el = item if item.name == "a" else None
            if not title_el:
                continue
            title = title_el.get_text(strip=True)

            if not title or is_hebrew_title(title):
                continue

            # TODO: verify selector — Comeet location element
            location_el = item.select_one("span.location, div.location, span.position-location")
            location = location_el.get_text(strip=True) if location_el else ""

            # TODO: verify selector — Comeet job URL (relative href on item or child anchor)
            link_el = item if item.name == "a" else item.select_one("a[href]")
            href = link_el.get("href", "") if link_el else ""
            if not href:
                continue
            if not href.startswith("http"):
                href = base_url.rstrip("/") + "/" + href.lstrip("/")

            jobs.append(JobPosting(
                company_name=company_name,
                title=title,
                location_raw=location,
                job_url=href,
                source=SOURCE,
                posted_date=scraped_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            ))
        except Exception as e:
            logger.warning("[comeet] Parse error for %s: %s", company_name, e)
            continue

    logger.info("[comeet] %s → %d jobs", company_name, len(jobs))
    return jobs


async def verify_slug(slug: str, timeout: int = 5) -> bool:
    """Return True if www.comeet.com/jobs/{slug} returns HTTP 200."""
    url = _comeet_url(slug)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, follow_redirects=True)
            return resp.status_code == 200
    except httpx.RequestError:
        return False
    except httpx.HTTPStatusError:
        return False


async def verify_all_slugs(companies: list[dict]) -> dict[str, bool]:
    """
    Verify all Comeet slugs from the company list.
    Returns {company_name: True/False}.
    """
    results = {}
    comeet_companies = [c for c in companies if c.get("comeet_slug")]

    for company in comeet_companies:
        name = company["name"]
        slug = company["comeet_slug"]
        ok = await verify_slug(slug)
        status = "✓" if ok else "✗"
        print(f"  {status} {name}: {slug} → {'OK' if ok else 'FAILED'}")
        results[name] = ok
        await asyncio.sleep(0.5)

    return results
