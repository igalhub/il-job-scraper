import asyncio
import logging
import random
from datetime import datetime, timezone
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup
from fake_useragent import UserAgent

from scrapers.playwright_scraper import scrape_with_playwright
from scrapers.utils import is_hebrew_title, parse_relative_date
from storage.models import JobPosting

logger = logging.getLogger(__name__)

BASE_URL = "https://www.alljobs.co.il/SearchResults.aspx"
SOURCE = "alljobs"

_ua = UserAgent()


async def _fetch_html(keyword: str, timeout: int) -> str:
    url = f"{BASE_URL}?position={quote_plus(keyword)}&type=1"
    headers = {"User-Agent": _ua.random, "Accept-Language": "en-US,en;q=0.9"}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers, follow_redirects=True)
            resp.raise_for_status()
            return resp.text
    except httpx.HTTPStatusError as e:
        logger.warning("[alljobs] HTTP %s for '%s': %s", e.response.status_code, keyword, e)
        return ""
    except httpx.TimeoutException as e:
        logger.warning("[alljobs] Timeout for '%s': %s", keyword, e)
        return ""
    except httpx.RequestError as e:
        logger.warning("[alljobs] Request error for '%s': %s", keyword, e)
        return ""


def _parse_jobs(html: str, scraped_at: datetime) -> list[JobPosting]:
    soup = BeautifulSoup(html, "lxml")
    jobs: list[JobPosting] = []

    # TODO: verify selector — alljobs.co.il HTML structure needs manual inspection
    items = soup.select("div.job-item, li.job-item, div.position-item")

    for item in items:
        try:
            # TODO: verify selector — title element
            title_el = item.select_one("h2.job-title, a.job-name, span.job-title, h3.job-title")
            if not title_el:
                continue
            title = title_el.get_text(strip=True)

            if not title or is_hebrew_title(title):
                continue

            # TODO: verify selector — company element
            company_el = item.select_one("span.company-name, div.company-name, a.company-link")
            company = company_el.get_text(strip=True) if company_el else "Unknown"

            # TODO: verify selector — location element
            location_el = item.select_one("span.job-location, div.location, span.location")
            location = location_el.get_text(strip=True) if location_el else ""

            # TODO: verify selector — job URL
            link_el = item.select_one("a[href]")
            if not link_el:
                continue
            href = link_el.get("href", "")
            if not href.startswith("http"):
                href = "https://www.alljobs.co.il" + href

            # TODO: verify selector — date element
            date_el = item.select_one("span.date, div.job-date, span.job-date")
            raw_date = date_el.get_text(strip=True) if date_el else ""
            posted_date = parse_relative_date(raw_date, scraped_at)

            jobs.append(JobPosting(
                company_name=company,
                title=title,
                location_raw=location,
                job_url=href,
                source=SOURCE,
                posted_date=posted_date,
            ))
        except Exception as e:
            logger.warning("[alljobs] Parse error on item: %s", e)
            continue

    return jobs


async def scrape(keywords: list[str], timeout: int = 30) -> list[JobPosting]:
    """
    Scrape AllJobs for a list of role keywords.
    Primary: httpx + fake-useragent + 2s delay between keywords.
    Fallback: Playwright if httpx returns empty HTML.
    Final: skip + log.
    """
    all_jobs: list[JobPosting] = []
    scraped_at = datetime.now(timezone.utc)

    for keyword in keywords:
        print(f"[AllJobs] Scraping {keyword}...")
        try:
            html = await _fetch_html(keyword, timeout=timeout)

            if not html or "<body" not in html.lower():
                logger.info("[alljobs] httpx returned empty for '%s', trying Playwright", keyword)
                url = f"{BASE_URL}?position={quote_plus(keyword)}&type=1"
                # TODO: verify selector — Playwright wait selector for AllJobs job list
                html = await scrape_with_playwright(url, wait_selector=None, timeout=timeout)

            if html:
                jobs = _parse_jobs(html, scraped_at)
                logger.info("[alljobs] '%s' → %d jobs", keyword, len(jobs))
                all_jobs.extend(jobs)
            else:
                logger.warning("[alljobs] No HTML for '%s' after fallback — skipping", keyword)

        except Exception as e:
            logger.error("[alljobs] Unexpected error for '%s': %s: %s", keyword, type(e).__name__, e)

        await asyncio.sleep(random.uniform(2.0, 3.0))

    return all_jobs
