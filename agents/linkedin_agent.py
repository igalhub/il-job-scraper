"""
LinkedIn Agent — queries Apify LinkedIn Jobs Scraper with 8 pre-built Israel search URLs.
URLs are read from config/linkedin_urls.yaml; location is baked into each URL to bypass
the broken geoid filter (April 2026 Apify bug).
Filters results client-side by fuzzy company name match (threshold 85%).
"""
import asyncio
import logging
from urllib.parse import urlparse, urlunparse

from thefuzz import fuzz

from config.loader import get_linkedin_urls, load_companies, load_settings
from logging_config import log_scrape_error
from mcp.apify_client import ApifyError, run_linkedin_jobs_by_url
from notifications.router import send_alert
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE = "linkedin"
FUZZY_THRESHOLD = 85

LINKEDIN_WORK_MODE_MAP = {
    "1": "In Office",
    "2": "Remote",
    "3": "Hybrid",
}


def _normalize_linkedin_url(url: str) -> str:
    """Strip all query parameters from a LinkedIn job URL.

    The Apify actor appends tracking params (position=, refId=, trackingId=) that
    differ across queries, causing the same job to appear as distinct URLs and fire
    duplicate Telegram alerts. Normalise to the bare path before dedup and DB write.
    """
    parsed = urlparse(url)
    return urlunparse(parsed._replace(query="", fragment=""))


def _parse_linkedin_item(item: dict, company_names: list[str]) -> JobPosting | None:
    """Convert one Apify result to JobPosting, or None if it doesn't match our company list."""
    company_raw = item.get("company", item.get("companyName", "")).strip()
    if not company_raw:
        return None

    # Fuzzy match against known companies
    best_score = 0
    best_match = ""
    for name in company_names:
        score = fuzz.token_sort_ratio(company_raw.lower(), name.lower())
        if score > best_score:
            best_score = score
            best_match = name

    if best_score < FUZZY_THRESHOLD:
        return None

    title = item.get("title", item.get("jobTitle", "")).strip()
    if not title:
        return None

    # Actor response uses 'link' as the job URL field
    url = item.get("link", item.get("jobUrl", item.get("url", ""))).strip()
    if not url:
        return None
    url = _normalize_linkedin_url(url)

    location = item.get("location", item.get("jobLocation", "")).strip()

    # Actor returns workplaceType: "1"=On-site, "2"=Remote, "3"=Hybrid
    workplace_type = str(item.get("workplaceType", item.get("workType", ""))).strip()
    work_mode = LINKEDIN_WORK_MODE_MAP.get(workplace_type, "Unknown")

    # Actor uses 'descriptionText' for plain-text description
    description = item.get("descriptionText", item.get("description", ""))[:2000]

    posted_date = item.get("postedAt", "")

    return JobPosting(
        company_name=best_match,
        title=title,
        location_raw=location,
        work_mode=work_mode,
        job_url=url,
        source=SOURCE,
        raw_description=description,
        posted_date=posted_date or None,
    )


async def _send_partial_failure_alert(
    failures: list[tuple[str, str]], total: int
) -> None:
    succeeded = total - len(failures)
    failed_lines = "\n".join(f"• {label} ({err})" for label, err in failures)
    text = (
        f"⚠️ <b>LinkedIn scraper — partial failure</b>\n\n"
        f"{len(failures)} of {total} queries failed:\n"
        f"{failed_lines}\n\n"
        f"{succeeded} of {total} succeeded."
    )
    await send_alert(text)


async def run(timeout: int = 300) -> list[JobPosting]:
    """
    Run 8 Israel-wide role queries via Apify using pre-built LinkedIn search URLs.
    Each query returns up to 25 results; filtered client-side by company name.
    Skips (logs + continues) on ApifyError after retry exhausted.
    Sends one Telegram alert after the loop if some (but not all) queries failed.
    """
    role_urls = get_linkedin_urls()
    company_names = [c["name"] for c in load_companies()]
    settings = load_settings()
    max_results = settings.get("scraping", {}).get("max_linkedin_results_per_query", 25)

    total_queries = len(role_urls)
    failures: list[tuple[str, str]] = []  # (label, error_type)
    all_jobs: list[JobPosting] = []

    for role_cat, entry in role_urls.items():
        search_url = entry["url"]
        label = entry.get("label", role_cat)
        print(f"[LinkedIn] Querying {role_cat}: '{label}'...")
        try:
            items = await run_linkedin_jobs_by_url(
                search_url=search_url,
                max_results=max_results,
                timeout=timeout,
            )
            matched = 0
            for item in items:
                job = _parse_linkedin_item(item, company_names)
                if job:
                    all_jobs.append(job)
                    matched += 1
            logger.info(
                "[linkedin] '%s' → %d results, %d matched companies",
                label, len(items), matched,
            )
        except ApifyError as e:
            log_scrape_error("linkedin_agent", role_cat, e)
            logger.warning("[linkedin] Skipping '%s' after retry exhausted", label)
            failures.append((label, type(e).__name__))
        except Exception as e:
            log_scrape_error("linkedin_agent", role_cat, e)

        await asyncio.sleep(1.0)

    if 0 < len(failures) < total_queries:
        await _send_partial_failure_alert(failures, total_queries)

    logger.info("[linkedin] Total jobs after company filter: %d", len(all_jobs))
    return all_jobs
