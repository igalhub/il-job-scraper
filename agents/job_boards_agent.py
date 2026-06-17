"""
Job Boards Agent — runs AllJobs, Drushim, and Comeet scrapers concurrently.
"""
import asyncio
import logging

from config.loader import get_comeet_companies, get_role_keywords
from scrapers import alljobs, comeet, drushim
from storage.models import JobPosting

logger = logging.getLogger(__name__)


def _all_keywords() -> list[str]:
    """Flatten all role keywords into a deduplicated list for board searches."""
    seen: set[str] = set()
    result: list[str] = []
    for kws in get_role_keywords().values():
        for kw in kws:
            if kw not in seen:
                seen.add(kw)
                result.append(kw)
    return result


async def _run_alljobs(timeout: int) -> list[JobPosting]:
    keywords = _all_keywords()
    try:
        return await alljobs.scrape(keywords, timeout=timeout)
    except Exception as e:
        logger.error("[job_boards] AllJobs failed: %s: %s", type(e).__name__, e)
        return []


async def _run_drushim(timeout: int) -> list[JobPosting]:
    keywords = _all_keywords()
    try:
        return await drushim.scrape(keywords, timeout=timeout)
    except Exception as e:
        logger.error("[job_boards] Drushim failed: %s: %s", type(e).__name__, e)
        return []


async def _run_comeet(timeout: int) -> list[JobPosting]:
    comeet_companies = get_comeet_companies()
    if not comeet_companies:
        return []

    tasks = [
        comeet.scrape(c["name"], c["comeet_slug"], timeout=timeout)
        for c in comeet_companies
    ]
    try:
        results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        logger.error("[job_boards] Comeet gather failed: %s", e)
        return []

    all_jobs: list[JobPosting] = []
    for r in results:
        if isinstance(r, Exception):
            logger.error("[job_boards] Comeet scrape task error: %s", r)
        else:
            all_jobs.extend(r)
    return all_jobs


async def run(timeout: int = 30) -> list[JobPosting]:
    """
    Run AllJobs, Drushim, and Comeet concurrently.
    One source failing never stops the others.
    """
    alljobs_jobs, drushim_jobs, comeet_jobs = await asyncio.gather(
        _run_alljobs(timeout),
        _run_drushim(timeout),
        _run_comeet(timeout),
    )
    total = alljobs_jobs + drushim_jobs + comeet_jobs
    logger.info(
        "[job_boards] AllJobs=%d Drushim=%d Comeet=%d Total=%d",
        len(alljobs_jobs), len(drushim_jobs), len(comeet_jobs), len(total),
    )
    return total
