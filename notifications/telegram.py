"""
Telegram notifier — stub for Phase 4.
Full implementation in Phase 5.
"""
import logging

from storage.models import JobPosting, RunSummary

logger = logging.getLogger(__name__)


async def send_instant_alert(job: JobPosting) -> None:
    logger.debug("[telegram] send_instant_alert stub for: %s @ %s", job.title, job.company_name)


async def send_digest(summary: RunSummary) -> None:
    logger.debug("[telegram] send_digest stub — %d new jobs", summary.jobs_new)


async def send_message(text: str) -> bool:
    logger.debug("[telegram] send_message stub: %s", text[:80])
    return True
