"""
Orchestrator — coordinates all agents, writes run record, handles failures.
"""
import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from config.loader import get_active_companies, load_companies, load_settings
from logging_config import log_scrape_error
from scrapers.playwright_scraper import close_browser
from storage.db import (
    DB_PATH,
    get_degraded_companies,
    get_last_successful_run,
    init_db,
    seed_companies,
    write_run,
)
from storage.models import JobPosting, RunSummary

logger = logging.getLogger(__name__)


class AbortError(Exception):
    """Run aborted intentionally — alert already sent, do not trigger generic failure path."""


async def _send_failure_alert(message: str) -> None:
    """Best-effort Telegram alert on pipeline failure. Never raises."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not bot_token or not chat_id:
        return
    try:
        import httpx
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": message},
            )
    except Exception as e:
        logger.error("[orchestrator] Failed to send Telegram failure alert: %s", e)


def _check_missed_runs(db_path: Path, settings: dict) -> tuple[int, str | None]:
    """
    Return (missed_count, last_run_at) if scheduled runs were missed, else (0, None).
    First run (no previous record) always returns (0, None).
    """
    last_run_at = get_last_successful_run(db_path)
    if last_run_at is None:
        return 0, None

    run_days = settings.get("schedule", {}).get("run_days", ["sunday", "tuesday", "thursday"])
    expected_interval_seconds = (7 * 24 * 3600) / max(len(run_days), 1)
    threshold = settings.get("expiry", {}).get("missed_runs_threshold", 3)

    last_dt = datetime.fromisoformat(last_run_at)
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=timezone.utc)
    gap_seconds = (datetime.now(timezone.utc) - last_dt).total_seconds()

    if gap_seconds > threshold * expected_interval_seconds:
        missed_count = int(gap_seconds / expected_interval_seconds)
        return missed_count, last_run_at
    return 0, None


def _estimate_cost(linkedin_results: int, new_jobs_scored: int) -> dict:
    """Rough cost estimate for this run."""
    settings = load_settings()
    apify_cost_per_result = settings.get("apify", {}).get("cost_per_result", 0.001)
    apify_cost = round(linkedin_results * apify_cost_per_result, 4)
    # Claude scoring: ~$0.0001 per job (Sonnet 4.6 with prompt caching)
    claude_cost = round(new_jobs_scored * 0.0001, 4)
    return {"apify": apify_cost, "claude": claude_cost, "total": round(apify_cost + claude_cost, 4)}


async def run(
    db_path: Path = DB_PATH,
    dry_run: bool = False,
    single_company: str | None = None,
    single_agent: str | None = None,
    timeout: int = 30,
) -> RunSummary:
    """
    Full pipeline run.
    Returns RunSummary. Writes run record to DB (even on failure).
    Sends Telegram alert on unhandled exception.
    """
    from agents import careers_agent, job_boards_agent, linkedin_agent
    from agents import enrichment_agent
    from notifications.router import send_alert, send_digest, send_instant_alert
    from startup_check import check_apify_balance

    started_at = datetime.now(timezone.utc).isoformat()
    run_status = "success"
    errors = 0
    all_jobs: list[JobPosting] = []
    new_count = 0
    sources: dict[str, int] = {}

    try:
        init_db(db_path)
        seed_companies(load_companies(), db_path)

        min_balance_usd = load_settings().get("apify", {}).get("min_balance_usd", 1.0)
        balance_ok, balance_msg = await check_apify_balance(
            os.getenv("APIFY_TOKEN", ""), min_balance_usd
        )
        if not balance_ok:
            run_status = "failed"
            errors += 1
            logger.error("[orchestrator] Aborting run: %s", balance_msg)
            await send_alert(
                f"❌ IL Job Scraper run aborted\n{balance_msg}", level="error"
            )
            raise AbortError(balance_msg)

        settings = load_settings()
        linkedin_enabled = settings.get("sources", {}).get("linkedin", True)
        if not linkedin_enabled:
            logger.info("[orchestrator] LinkedIn source disabled — Apify limit reached, resets 2026-07-17")
        missed_count, last_run_at = _check_missed_runs(db_path, settings)
        if missed_count > 0:
            logger.warning("[orchestrator] %d scheduled run(s) missed since %s", missed_count, last_run_at)
            await send_alert(
                f"⚠️ IL Job Scraper: {missed_count} scheduled run(s) missed.\n"
                f"Last successful run: {last_run_at}",
                level="warning",
            )

        companies = get_active_companies()
        if single_company:
            companies = [c for c in companies if c["name"].lower() == single_company.lower()]
            if not companies:
                logger.warning("[orchestrator] Company '%s' not found", single_company)

        # Run source agents
        if single_agent == "careers" or single_agent is None:
            careers_jobs = await careers_agent.run(companies, timeout=timeout, dry_run=dry_run)
            all_jobs.extend(careers_jobs)
            sources["careers_page"] = len(careers_jobs)

        if (single_agent == "linkedin" or single_agent is None) and linkedin_enabled:
            if not single_company:  # LinkedIn queries are not per-company
                # Apify actor takes 2-3 min per query; ignore the page-scraping timeout
                linkedin_jobs = await linkedin_agent.run(timeout=300)
                all_jobs.extend(linkedin_jobs)
                sources["linkedin"] = len(linkedin_jobs)

        if single_agent == "boards" or single_agent is None:
            if not single_company:
                boards_jobs = await job_boards_agent.run(timeout=timeout)
                all_jobs.extend(boards_jobs)
                for src in ("greenhouse", "lever"):
                    sources[src] = sum(1 for j in boards_jobs if j.source == src)

        logger.info("[orchestrator] Total raw jobs collected: %d", len(all_jobs))

        # Enrichment + DB write
        if not dry_run and all_jobs:
            # Write a provisional run record to get a run_id for expiry tracking
            provisional_run = {
                "started_at": started_at,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "jobs_found": len(all_jobs),
                "jobs_new": 0,
                "jobs_expired": 0,
                "errors": errors,
                "status": "running",
                "estimated_cost": None,
                "sources_summary": json.dumps(sources),
            }
            run_id = write_run(provisional_run, db_path)

            enriched_jobs, new_count = await enrichment_agent.run(all_jobs, run_id, db_path)

            # Instant Telegram alerts for high-scoring new jobs
            for job in enriched_jobs:
                if job.relevance_score >= float(os.getenv("TELEGRAM_ALERT_THRESHOLD", "0.7")):
                    await send_instant_alert(job)

        elif dry_run:
            logger.info("[orchestrator] DRY RUN — skipping DB write and Telegram alerts")
            run_id = 0

    except AbortError:
        pass  # status, errors, and alert already handled above

    except Exception as exc:
        run_status = "failed"
        errors += 1
        log_scrape_error("orchestrator", "pipeline", exc)
        msg = f"❌ IL Job Scraper run FAILED\n{type(exc).__name__}: {exc}\nCheck errors.log"
        await _send_failure_alert(msg)

    finally:
        await close_browser()

    completed_at = datetime.now(timezone.utc).isoformat()
    cost = _estimate_cost(
        linkedin_results=sources.get("linkedin", 0),
        new_jobs_scored=new_count,
    )

    summary = RunSummary(
        started_at=started_at,
        completed_at=completed_at,
        jobs_found=len(all_jobs),
        jobs_new=new_count,
        errors=errors,
        status=run_status,
        sources=sources,
        estimated_cost=cost,
        degraded_companies=get_degraded_companies(db_path=db_path),
    )

    if not dry_run:
        final_run = {
            "started_at": started_at,
            "completed_at": completed_at,
            "jobs_found": len(all_jobs),
            "jobs_new": new_count,
            "jobs_expired": 0,
            "errors": errors,
            "status": run_status,
            "estimated_cost": json.dumps(cost),
            "sources_summary": json.dumps(sources),
        }
        write_run(final_run, db_path)

        if run_status == "success" and not single_company:
            await send_digest(summary)

    return summary
