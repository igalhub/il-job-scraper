"""
Job Boards Agent — runs Greenhouse and Lever scrapers concurrently.
"""
import asyncio
import logging

from config.loader import get_greenhouse_companies, get_lever_companies
from scrapers import greenhouse, lever
from storage.models import JobPosting

logger = logging.getLogger(__name__)


async def _run_greenhouse(timeout: int) -> list[JobPosting]:
    companies = get_greenhouse_companies()
    if not companies:
        return []

    tasks = [
        greenhouse.scrape(c["name"], c["greenhouse_slug"], timeout=timeout)
        for c in companies
    ]
    try:
        results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        logger.error("[job_boards] Greenhouse gather failed: %s", e)
        return []

    all_jobs: list[JobPosting] = []
    for r in results:
        if isinstance(r, Exception):
            logger.error("[job_boards] Greenhouse scrape task error: %s", r)
        else:
            all_jobs.extend(r)
    return all_jobs


async def _run_lever(timeout: int) -> list[JobPosting]:
    companies = get_lever_companies()
    if not companies:
        return []

    tasks = [
        lever.scrape(c["name"], c["lever_slug"], timeout=timeout)
        for c in companies
    ]
    try:
        results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        logger.error("[job_boards] Lever gather failed: %s", e)
        return []

    all_jobs: list[JobPosting] = []
    for r in results:
        if isinstance(r, Exception):
            logger.error("[job_boards] Lever scrape task error: %s", r)
        else:
            all_jobs.extend(r)
    return all_jobs


async def run(timeout: int = 30) -> list[JobPosting]:
    """
    Run Greenhouse and Lever concurrently.
    One source failing never stops the other.
    """
    greenhouse_jobs, lever_jobs = await asyncio.gather(
        _run_greenhouse(timeout),
        _run_lever(timeout),
    )
    total = greenhouse_jobs + lever_jobs
    logger.info(
        "[job_boards] Greenhouse=%d Lever=%d Total=%d",
        len(greenhouse_jobs), len(lever_jobs), len(total),
    )
    return total
