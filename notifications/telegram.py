import html
import logging
import os
from pathlib import Path

import httpx

from storage.models import JobPosting, RunSummary

logger = logging.getLogger(__name__)

STARS = {
    (0.9, 1.0): "★★★★★",
    (0.7, 0.9): "★★★★☆",
    (0.5, 0.7): "★★★☆☆",
    (0.3, 0.5): "★★☆☆☆",
    (0.0, 0.3): "★☆☆☆☆",
}

WORK_MODE_ICONS = {
    "In Office": "🏢",
    "Hybrid": "🔀",
    "Remote": "🏠",
    "Unknown": "📍",
}


def _stars(score: float) -> str:
    for (low, high), label in STARS.items():
        if low <= score <= high:
            return label
    return "★☆☆☆☆"


async def send_message(text: str, timeout: int = 10) -> bool:
    """Send a Telegram message. Returns True on success, False on any failure. Never raises."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not bot_token or not chat_id:
        logger.warning("[telegram] BOT_TOKEN or CHAT_ID not set — skipping message")
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            )
            if resp.status_code == 200:
                return True
            logger.error("[telegram] Send failed HTTP %s: %s", resp.status_code, resp.text[:200])
            return False
    except httpx.TimeoutException as e:
        logger.error("[telegram] Timeout sending message: %s", e)
        return False
    except httpx.RequestError as e:
        logger.error("[telegram] Request error sending message: %s", e)
        return False


async def send_instant_alert(job: JobPosting) -> bool:
    """Send instant alert for a high-scoring new job (score ≥ TELEGRAM_ALERT_THRESHOLD)."""
    threshold = float(os.getenv("TELEGRAM_ALERT_THRESHOLD", "0.7"))
    if job.relevance_score < threshold:
        return False

    icon = WORK_MODE_ICONS.get(job.work_mode, "📍")
    location_str = f"{job.city or job.location_raw or 'Israel'} · {job.work_mode}"

    text = (
        f"🔔 <b>New job match!</b>\n\n"
        f"📌 {html.escape(job.title)}\n"
        f"🏢 {html.escape(job.company_name)}\n"
        f"📍 {html.escape(location_str)}\n"
        f"⭐ Score: {job.relevance_score:.2f} · Source: {job.source.replace('_', ' ').title()}\n\n"
        f"🔗 {html.escape(job.job_url)}"
    )
    return await send_message(text)


async def send_digest(summary: RunSummary) -> bool:
    """Send end-of-run digest with top matches, cost, and error count."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    try:
        dt_utc = datetime.fromisoformat(summary.started_at.replace("Z", "+00:00"))
        # started_at is always stored as UTC (agents/orchestrator.py) — convert to
        # local Israel time for display. zoneinfo handles the IDT/IST seasonal
        # transition automatically; don't hardcode a fixed UTC+3 offset.
        dt_local = dt_utc.astimezone(ZoneInfo("Asia/Jerusalem"))
        date_str = dt_local.strftime("%a %d %b %Y · %H:%M")
    except (ValueError, AttributeError):
        date_str = summary.started_at[:16]

    # Show a count line for every source the run actually attempted, including
    # zero counts — omitting 0-count sources previously hid Greenhouse/Lever
    # whenever they legitimately found nothing that run.
    sources_line = "  ".join(
        f"{src}: {count}" for src, count in summary.sources.items()
    )

    cost_str = ""
    if summary.estimated_cost:
        total = summary.estimated_cost.get("total", 0)
        cost_str = f"\n💰 Est. cost: ~${total:.2f}"

    expired_str = f"  🗑 {summary.jobs_expired} expired" if summary.jobs_expired else ""

    status_icon = "✅" if summary.status == "success" else "⚠️" if summary.status == "partial" else "❌"

    text = (
        f"📊 <b>IL Job Scraper — Run complete</b>\n"
        f"{date_str}\n\n"
        f"{status_icon} {summary.jobs_new} new jobs found{expired_str}\n"
        f"{sources_line}"
        f"{cost_str}"
    )

    if summary.errors > 0:
        text += f"\n⚠️ {summary.errors} scrape errors — check errors.log"

    # ILS-030: consecutive_failures (config/companies.yaml stays the sole source of
    # truth for real scraping eligibility) surfaced here instead of dashboard-only,
    # since a working signal sitting unnoticed was the actual failure mode (ILS-028).
    if summary.degraded_companies:
        names = ", ".join(html.escape(name) for name in summary.degraded_companies)
        if len(summary.degraded_companies) == 1:
            text += f"\n⚠️ {names} has been failing to scrape repeatedly"
        else:
            text += (
                f"\n⚠️ {len(summary.degraded_companies)} companies have been failing "
                f"to scrape repeatedly: {names}"
            )

    return await send_message(text)


async def send_tailor_complete(
    *,
    job_title: str,
    company: str,
    output_path: Path,
    template: str,
    job_score: float | None = None,
    job_id: int | None = None,
    url: str | None = None,
    base_template: str | None = None,
) -> bool:
    """Send Telegram notification when CV Tailor finishes generating a .docx."""
    if job_id is not None:
        regen = f"python main.py tailor --job-id {job_id}"
    else:
        regen = f'python main.py tailor --url "{html.escape(url or "")}"'
    if base_template:
        regen += f" --base {base_template}"

    score_str = f"  |  ⭐ Job score: {job_score:.2f}" if job_score is not None else ""
    title_line = f"📌 {html.escape(job_title)} @ {html.escape(company)}" if company else f"📌 {html.escape(job_title)}"
    open_path = html.escape(str(output_path.resolve()))

    text = (
        f"✅ <b>CV Tailor complete</b>\n\n"
        f"{title_line}\n"
        f"📄 {html.escape(output_path.name)}\n"
        f"🎯 Template: {template}{score_str}\n\n"
        f"▶ To regenerate:\n<code>{regen}</code>\n\n"
        f"▶ To open:\n<code>xdg-open {open_path}</code>"
    )
    return await send_message(text)


async def send_test_ping() -> bool:
    """Send a test message to verify Telegram connectivity."""
    return await send_message("✅ IL Job Scraper — Telegram test ping OK")
