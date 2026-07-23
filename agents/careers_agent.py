"""
Careers Agent — scrapes company career pages.
Strategy per company: Playwright → httpx+BS4 → Firecrawl (optional) → skip.
Skips companies tagged scraper='linkedin_only'.
"""
import asyncio
import logging
import random

import httpx
from bs4 import BeautifulSoup
from fake_useragent import UserAgent

from logging_config import log_scrape_error
from mcp import firecrawl
from scrapers.playwright_scraper import scrape_with_playwright
from scrapers.utils import is_hebrew_title
from storage.db import increment_company_failures, reset_company_failures
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE = "careers_page"
_ua = UserAgent()
_sem = asyncio.Semaphore(5)

# Exact matches only — complete strings that are never real job titles.
_NAV_EXACT = {
    "learn more", "apply now", "apply here", "view job", "see job",
    "click here", "open role", "see more", "view position", "read more",
    "find out more", "join us", "view all jobs", "see all jobs",
    "all jobs", "all positions", "all openings", "explore jobs",
    # Bare category/department-filter labels (ILS-051/052) — confirmed live on Taboola's and
    # Outbrain's careers_page scrapes, landing at the scorer's 0.5 fallback score since they have
    # no real signal to differentiate on. Exact-match only, same rationale as above: a real title
    # is never *exactly* "Product" or "General" on its own (real titles are "Product Manager",
    # "General Counsel", etc.) — substring matching here would risk catching real titles that
    # happen to contain these words.
    "see jobs", "2 positions", "business strategy", "content policy",
    "data & analytics", "engineering & technology", "finance & legal",
    "general", "marketing & growth", "office operations", "people & recruiting",
    "product",
}
# Only these are safe as prefix matches — real titles never start with
# these exact punctuated forms.
_NAV_PREFIXES = {
    "apply →", "apply >", "apply »",
    # ILS-051/052: careers-page chrome, confirmed live (Taboola/Outbrain) — never a real title prefix.
    "skip to ", "![",
}

_MAX_TITLE_LEN = 120


def _is_nav_text(text: str) -> bool:
    """True if text is navigation UI chrome ("Learn More", "Apply →"), not a job title.

    Two-list design, not a flat substring list: bare "apply" or "open role" as a
    substring/prefix match were tried and both filtered out real job titles
    ("Terraform Apply Automation Engineer", "Open Roles Manager"). Only exact
    strings and a small set of punctuated prefixes are safe to match.
    """
    t = text.lower().strip()
    return t in _NAV_EXACT or any(t.startswith(p) for p in _NAV_PREFIXES)


def _anchor_title(anchor) -> str:
    """Extract title text from an anchor element without concatenating metadata children.

    Greenhouse-style pages nest location and department spans inside the same anchor
    as the title. Taking get_text() on the anchor concatenates all of them. Explicit
    decision tree (not threshold-tweaking):
    1. Heading child (h1-h5) with text > 3 chars — most reliable signal of a title.
    2. `.pos_name` child (Comeet WP-plugin pages, e.g. Aqua Security) — a deterministic,
       class-based signal. Checked before the generic fallback because on these pages
       the title is NOT the first non-nav child (location/department come first in DOM
       order) — the generic heuristic in step 3 picks the wrong element here. Confirmed
       via a live Playwright fetch during ILS-031's investigation (not inferred from
       rendered text) that `.pos_location`/`.pos_department`/`.pos_name` appear in that
       order as siblings, with no heading tags at all. This is intentionally narrow —
       ILS-031 found eToro uses a different, unrelated Comeet embed mechanism with no
       `.pos_name` equivalent, so this is not a generic "Comeet fix."
    3. First `<p>` tag anywhere in the anchor's subtree (ILS-044, e.g. Wiz) — some pages
       nest the title several levels deep in a bare `<p>` with no semantic class, inside
       a single large wrapper div that is itself the anchor's only real direct child.
       Step 4 below only looks at *direct* children, and `get_text()`'s recursion
       concatenates title+department+location together when the title isn't a direct
       child itself. `anchor.find("p")` does a depth-first, document-order search, so it
       finds the title's `<p>` correctly as long as it appears before any
       department/location `<p>` in source order — confirmed via a live Playwright fetch
       during ILS-044's investigation that this holds for Wiz's grid layout. Placed after
       `.pos_name` deliberately: Aqua Security's Comeet markup uses `<p>` tags for
       location/department too, in `.pos_location`/`.pos_department`/`.pos_name` order,
       so a `<p>` scan run *before* the `.pos_name` check would grab the wrong element.
    4. First non-nav child element with text > 3 chars — usually the title on pages
       where it's listed before department/location.
    5. Last resort: full anchor text — still filtered by _MAX_TITLE_LEN downstream.

    The > 3 threshold (not > 2) matters: > 2 let location spans like "Tel Aviv"
    through as titles. 3-char real titles (CEO, SRE, CTO) are rare and low-value
    enough on careers pages that losing them to the fallback path is an acceptable
    trade-off.
    """
    for tag in ("h1", "h2", "h3", "h4", "h5"):
        el = anchor.find(tag)
        if el:
            text = el.get_text(strip=True)
            if len(text) > 3:
                return text
    pos_name_el = anchor.select_one(".pos_name")
    if pos_name_el:
        text = pos_name_el.get_text(strip=True)
        if len(text) > 3:
            return text
    p_el = anchor.find("p")
    if p_el:
        text = p_el.get_text(strip=True)
        if len(text) > 3 and not _is_nav_text(text):
            return text
    for child in anchor.children:
        text = child.get_text(strip=True) if hasattr(child, "get_text") else str(child).strip()
        if len(text) > 3 and not _is_nav_text(text):
            return text
    return anchor.get_text(strip=True)


def _extract_jobs_from_html(html: str, company_name: str, base_url: str) -> list[JobPosting]:
    """
    Generic HTML job extractor — tries common career page patterns.
    Returns whatever it can find; empty list if nothing matches.
    """
    soup = BeautifulSoup(html, "lxml")
    jobs: list[JobPosting] = []

    # TODO: verify selector — generic career page selectors; company-specific parsers may be needed
    job_containers = soup.select(
        "li.job, div.job, div.position, article.job, "
        "div.job-listing, li.opening, div.opening, "
        "a.job-link, div.job-card, li.job-post"
    )

    if not job_containers:
        # Fallback: find all anchor tags that look like job links
        job_containers = [
            a for a in soup.find_all("a", href=True)
            if any(kw in (a.get("href", "") + a.get_text()).lower()
                   for kw in ("job", "position", "career", "opening", "role"))
        ]

    for item in job_containers[:50]:  # cap at 50 per company
        try:
            title_el = (
                item.select_one("h1, h2, h3, h4, span.title, div.title, .job-title")
                or (item if item.name == "a" else None)
            )
            if not title_el:
                continue
            if title_el.name == "a":
                title = _anchor_title(title_el)
            else:
                title = title_el.get_text(strip=True)
            if not title or len(title) < 3 or len(title) > _MAX_TITLE_LEN:
                continue
            if is_hebrew_title(title) or _is_nav_text(title):
                continue

            link_el = item if item.name == "a" else item.select_one("a[href]")
            href = link_el.get("href", "") if link_el else ""
            if not href:
                continue
            if not href.startswith("http"):
                from urllib.parse import urljoin
                href = urljoin(base_url, href)

            location_el = item.select_one(
                "span.location, div.location, .job-location, span.city, .pos_location"
            )
            location = location_el.get_text(strip=True) if location_el else ""

            jobs.append(JobPosting(
                company_name=company_name,
                title=title,
                location_raw=location,
                job_url=href,
                source=SOURCE,
            ))
        except Exception as e:
            logger.warning("[careers] Parse error for %s: %s", company_name, e)
            continue

    return jobs


def _extract_jobs_from_markdown(markdown: str, company_name: str, base_url: str) -> list[JobPosting]:
    """Extract job links from Firecrawl Markdown output."""
    import re
    jobs: list[JobPosting] = []
    # Find markdown links: [title](url)
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^\)]+)\)", markdown):
        title = match.group(1).strip()
        url = match.group(2).strip()
        if not title or is_hebrew_title(title) or len(title) < 3:
            continue
        if not any(kw in url.lower() for kw in ("job", "career", "position", "opening", "role")):
            continue
        jobs.append(JobPosting(
            company_name=company_name,
            title=title,
            job_url=url,
            source=SOURCE,
        ))
    return jobs[:50]


async def _scrape_one(company: dict, timeout: int, dry_run: bool = False) -> list[JobPosting]:
    name = company["name"]
    url = company.get("careers_url", "")
    if not url:
        logger.warning("[careers] No careers_url for %s — skipping", name)
        return []

    print(f"[Careers] Scraping {name}...")

    # Strategy 1: Playwright
    try:
        html = await scrape_with_playwright(url, timeout=timeout)
        if html and len(html) > 500:
            jobs = _extract_jobs_from_html(html, name, url)
            if jobs:
                reset_company_failures(name)
                return jobs
            logger.info("[careers] Playwright returned HTML but no jobs for %s", name)
    except Exception as e:
        log_scrape_error("careers_agent", name, e)

    # Strategy 2: httpx + BS4
    try:
        headers = {"User-Agent": _ua.random, "Accept-Language": "en-US,en;q=0.9"}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers, follow_redirects=True)
            resp.raise_for_status()
            html = resp.text
        if html and len(html) > 500:
            jobs = _extract_jobs_from_html(html, name, url)
            if jobs:
                reset_company_failures(name)
                return jobs
            logger.info("[careers] httpx returned HTML but no jobs for %s", name)
    except httpx.HTTPStatusError as e:
        log_scrape_error("careers_agent", name, e)
    except httpx.TimeoutException as e:
        log_scrape_error("careers_agent", name, e)
    except httpx.RequestError as e:
        log_scrape_error("careers_agent", name, e)

    # Strategy 3: Firecrawl (optional — only if API key set)
    if firecrawl.is_available():
        try:
            markdown = await firecrawl.scrape_url(url, timeout=timeout)
            if markdown:
                jobs = _extract_jobs_from_markdown(markdown, name, url)
                if jobs:
                    reset_company_failures(name)
                    return jobs
                logger.info("[careers] Firecrawl returned content but no jobs for %s", name)
        except Exception as e:
            log_scrape_error("careers_agent", name, e)

    # All strategies failed
    if dry_run:
        logger.info("[careers] DRY RUN — skipping increment_company_failures for %s", name)
    else:
        failures = increment_company_failures(name)
        logger.error(
            "[careers] All strategies failed for %s (failures: %d)",
            name, failures,
        )
    return []


async def run(companies: list[dict], timeout: int = 30, dry_run: bool = False) -> list[JobPosting]:
    """
    Scrape all active non-linkedin_only companies concurrently (semaphore=5).
    One company failure never stops the pipeline.
    """
    eligible = [c for c in companies if c.get("scraper", "full") != "linkedin_only"]
    logger.info("[careers] Scraping %d companies (semaphore=5)", len(eligible))

    async def _bounded(company: dict) -> list[JobPosting]:
        async with _sem:
            try:
                result = await _scrape_one(company, timeout=timeout, dry_run=dry_run)
                await asyncio.sleep(random.uniform(2.0, 3.0))
                return result
            except Exception as e:
                log_scrape_error("careers_agent", company.get("name", "unknown"), e)
                return []

    results = await asyncio.gather(*[_bounded(c) for c in eligible])
    all_jobs = [job for batch in results for job in batch]
    logger.info("[careers] Total jobs found: %d", len(all_jobs))
    return all_jobs
