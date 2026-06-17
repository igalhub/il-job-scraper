"""
LinkedIn Agent — queries Apify LinkedIn Jobs Scraper with 8 Israel-wide role queries.
Filters results client-side by fuzzy company name match (threshold 85%).
"""
import asyncio
import logging

from thefuzz import fuzz

from config.loader import get_role_keywords, load_companies, load_settings
from logging_config import log_scrape_error
from mcp.apify_client import ApifyError, run_linkedin_jobs
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE = "linkedin"
FUZZY_THRESHOLD = 85

LINKEDIN_WORK_MODE_MAP = {
    "1": "In Office",
    "2": "Remote",
    "3": "Hybrid",
}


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

    url = item.get("jobUrl", item.get("url", item.get("applyUrl", ""))).strip()
    if not url:
        return None

    location = item.get("location", item.get("jobLocation", "")).strip()

    # Work mode from LinkedIn structured field (f_WT values: 1=On-site, 2=Remote, 3=Hybrid)
    work_type_raw = str(item.get("workType", item.get("f_WT", ""))).strip()
    work_mode = LINKEDIN_WORK_MODE_MAP.get(work_type_raw, "Unknown")

    description = item.get("description", item.get("jobDescription", ""))[:2000]

    return JobPosting(
        company_name=best_match,
        title=title,
        location_raw=location,
        work_mode=work_mode,
        job_url=url,
        source=SOURCE,
        raw_description=description,
    )


async def run(timeout: int = 30) -> list[JobPosting]:
    """
    Run 8 Israel-wide role keyword queries via Apify.
    Each query returns up to 25 results; filtered client-side by company name.
    Skips (logs + continues) on ApifyError after retry exhausted.
    """
    role_keywords = get_role_keywords()
    company_names = [c["name"] for c in load_companies()]
    settings = load_settings()
    max_results = settings.get("scraping", {}).get("max_linkedin_results_per_query", 25)

    all_jobs: list[JobPosting] = []

    # One query per role category (8 total) — uses first keyword as representative
    for role_cat, keywords in role_keywords.items():
        primary_keyword = keywords[0]
        print(f"[LinkedIn] Querying {role_cat}: '{primary_keyword}'...")
        try:
            items = await run_linkedin_jobs(
                keyword=primary_keyword,
                location="Israel",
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
                primary_keyword, len(items), matched,
            )
        except ApifyError as e:
            log_scrape_error("linkedin_agent", role_cat, e)
            logger.warning("[linkedin] Skipping '%s' after retry exhausted", primary_keyword)
        except Exception as e:
            log_scrape_error("linkedin_agent", role_cat, e)

        await asyncio.sleep(1.0)

    logger.info("[linkedin] Total jobs after company filter: %d", len(all_jobs))
    return all_jobs
