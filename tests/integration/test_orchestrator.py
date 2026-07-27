"""
Integration tests for the Orchestrator.
All agents, DB, Telegram, and notification router are mocked — no live API calls.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from storage.db import init_db
from storage.models import JobPosting, RunSummary


def make_job(n: int = 1, **kwargs) -> JobPosting:
    defaults = dict(
        company_name="monday.com",
        title=f"DevOps Engineer {n}",
        job_url=f"https://monday.com/jobs/{n}",
        source="careers_page",
        region="central",
        relevance_score=0.85,
    )
    defaults.update(kwargs)
    return JobPosting(**defaults)


FAKE_JOBS = [make_job(i) for i in range(1, 4)]
BALANCE_OK = (True, "Apify balance $5.00 — OK")
BALANCE_LOW = (False, "Apify balance $0.20 is below the $1.00 threshold — LinkedIn scraping may fail mid-run")
BALANCE_DEGRADED = (True, "Apify API unreachable — skipping balance check (degraded mode)")


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    db = tmp_path / "test.db"
    init_db(db)
    return db


@pytest.mark.asyncio
async def test_run_record_written_on_success(tmp_db: Path) -> None:
    """Each successful run writes at least one row to the runs table via write_run."""
    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(FAKE_JOBS, len(FAKE_JOBS))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1) as mock_write:
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    assert mock_write.called


@pytest.mark.asyncio
async def test_sources_summary_includes_greenhouse_and_lever(tmp_db: Path) -> None:
    """
    Regression: job_boards_agent results tagged source='greenhouse'/'lever' must be
    counted into RunSummary.sources. Previously the per-source counting loop checked
    a fixed tuple of source names that no longer matched what job_boards_agent.py
    actually returned (a leftover from an earlier source-list change) — so
    Greenhouse/Lever counts were silently dropped even though the scrapers
    themselves worked.
    """
    boards_jobs = [
        make_job(1, source="greenhouse", job_url="https://boards-api.greenhouse.io/1"),
        make_job(2, source="greenhouse", job_url="https://boards-api.greenhouse.io/2"),
        make_job(3, source="lever", job_url="https://api.lever.co/1"),
    ]
    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=boards_jobs), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(boards_jobs, len(boards_jobs))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.sources["greenhouse"] == 2
    assert summary.sources["lever"] == 1
    # Exactly the sources this run actually attempted — no leftover keys from a
    # stale fixed tuple of source names (the historical class of bug this test guards).
    # linkedin_agent is mocked to return [] but is still attempted since ILS-029
    # re-enabled sources.linkedin in config/settings.yaml.
    assert set(summary.sources) == {"careers_page", "linkedin", "greenhouse", "lever"}


@pytest.mark.asyncio
async def test_failure_sends_telegram_alert(tmp_db: Path) -> None:
    """Unhandled exception in pipeline → _send_failure_alert called with error details."""
    alert_sent: list[str] = []

    async def fake_alert(message: str) -> None:
        alert_sent.append(message)

    with patch("agents.careers_agent.run", new_callable=AsyncMock,
               side_effect=RuntimeError("simulated crash")), \
         patch("agents.orchestrator._send_failure_alert", side_effect=fake_alert), \
         patch("agents.orchestrator.write_run", return_value=1), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "failed"
    assert len(alert_sent) == 1
    assert "FAILED" in alert_sent[0]
    assert "simulated crash" in alert_sent[0]


@pytest.mark.asyncio
async def test_dry_run_skips_enrichment_and_db_write(tmp_db: Path) -> None:
    """--dry-run flag: enrichment agent and DB write_run are not called."""
    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock) as mock_enrich, \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run") as mock_write_run:
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db, dry_run=True)

    mock_enrich.assert_not_called()
    mock_write_run.assert_not_called()
    assert summary.status == "success"


@pytest.mark.asyncio
async def test_single_company_filter(tmp_db: Path) -> None:
    """--company flag narrows the company list passed to careers agent to that company only."""
    scraped_companies: list[list] = []

    async def capture_run(companies: list[dict], **kwargs) -> list:
        scraped_companies.append([c["name"] for c in companies])
        return []

    with patch("agents.careers_agent.run", side_effect=capture_run), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock, return_value=([], 0)), \
         patch("notifications.router.send_digest", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        await orch_run(db_path=tmp_db, single_company="monday.com")

    assert scraped_companies, "careers_agent.run was not called"
    assert scraped_companies[0] == ["monday.com"]


@pytest.mark.asyncio
async def test_success_sends_digest(tmp_db: Path) -> None:
    """Successful run sends a Telegram digest summary at the end."""
    digests_sent: list[RunSummary] = []

    async def capture_digest(summary: RunSummary) -> bool:
        digests_sent.append(summary)
        return True

    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(FAKE_JOBS, len(FAKE_JOBS))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", side_effect=capture_digest), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    assert len(digests_sent) == 1
    assert digests_sent[0].jobs_new == len(FAKE_JOBS)


@pytest.mark.asyncio
async def test_single_company_run_does_not_send_digest(tmp_db: Path) -> None:
    """ILS-042: a --company-scoped run is a dev/QA smoke test, not a production run — it must
    not send a real Telegram digest, even on success. Full/unscoped runs are unaffected (see
    test_success_sends_digest)."""
    digests_sent: list = []

    async def capture_digest(summary: RunSummary) -> bool:
        digests_sent.append(summary)
        return True

    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(FAKE_JOBS, len(FAKE_JOBS))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", side_effect=capture_digest), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1) as mock_write_run:
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db, single_company="monday.com")

    assert summary.status == "success"
    assert digests_sent == [], "digest must not be sent for a --company-scoped run"
    assert mock_write_run.called, "run-history record must still be written for scoped runs"


@pytest.mark.asyncio
async def test_run_record_includes_cost_estimate(tmp_db: Path) -> None:
    """Final run record's estimated_cost JSON contains 'apify' and 'claude' keys."""
    write_calls: list[dict] = []

    def capture_write(run: dict, db_path: Path) -> int:
        write_calls.append(run)
        return 1

    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(FAKE_JOBS, len(FAKE_JOBS))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", side_effect=capture_write):
        from agents.orchestrator import run as orch_run
        await orch_run(db_path=tmp_db)

    final_call = write_calls[-1]
    cost = json.loads(final_call["estimated_cost"])
    assert "apify" in cost
    assert "claude" in cost


@pytest.mark.asyncio
async def test_run_record_includes_expired_count(tmp_db: Path) -> None:
    """Run record schema includes jobs_expired as a non-negative integer."""
    write_calls: list[dict] = []

    def capture_write(run: dict, db_path: Path) -> int:
        write_calls.append(run)
        return 1

    with patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=FAKE_JOBS), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.enrichment_agent.run", new_callable=AsyncMock,
               return_value=(FAKE_JOBS, len(FAKE_JOBS))), \
         patch("notifications.router.send_instant_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", side_effect=capture_write):
        from agents.orchestrator import run as orch_run
        await orch_run(db_path=tmp_db)

    final_call = write_calls[-1]
    assert "jobs_expired" in final_call
    assert isinstance(final_call["jobs_expired"], int)
    assert final_call["jobs_expired"] >= 0


@pytest.mark.asyncio
async def test_failure_does_not_send_digest(tmp_db: Path) -> None:
    """Failed run does NOT send a digest (only the failure alert fires)."""
    digests_sent: list = []

    async def capture_digest(summary: RunSummary) -> bool:
        digests_sent.append(summary)
        return True

    with patch("agents.careers_agent.run", new_callable=AsyncMock,
               side_effect=RuntimeError("boom")), \
         patch("agents.orchestrator._send_failure_alert", new_callable=AsyncMock), \
         patch("notifications.router.send_digest", side_effect=capture_digest), \
         patch("agents.orchestrator.write_run", return_value=1), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "failed"
    assert digests_sent == [], "digest must not be sent on failure"


@pytest.mark.asyncio
async def test_low_balance_aborts_run_and_sends_alert(tmp_db: Path) -> None:
    """Apify balance below threshold → run aborted, alert sent via router, status=failed."""
    alerts_sent: list[str] = []

    async def capture_alert(message: str, level: str = "warning") -> None:
        alerts_sent.append(message)

    with patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_LOW), \
         patch("notifications.router.send_alert", side_effect=capture_alert), \
         patch("agents.careers_agent.run", new_callable=AsyncMock) as mock_careers, \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "failed"
    assert summary.errors == 1
    assert len(alerts_sent) == 1
    assert "aborted" in alerts_sent[0].lower()
    mock_careers.assert_not_called()


@pytest.mark.asyncio
async def test_first_run_no_missed_run_alert(tmp_db: Path) -> None:
    """No previous run in DB (first run) → no missed-run alert."""
    alerts_sent: list[str] = []

    async def capture_alert(message: str, level: str = "warning") -> None:
        alerts_sent.append(message)

    with patch("agents.orchestrator.get_last_successful_run", return_value=None), \
         patch("notifications.router.send_alert", side_effect=capture_alert), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    assert alerts_sent == []


@pytest.mark.asyncio
async def test_recent_run_within_threshold_no_missed_alert(tmp_db: Path) -> None:
    """Last run 20h ago (well under the 7-day threshold) → no missed-run alert."""
    alerts_sent: list[str] = []

    async def capture_alert(message: str, level: str = "warning") -> None:
        alerts_sent.append(message)

    recent_run_at = (datetime.now(timezone.utc) - timedelta(hours=20)).isoformat()

    with patch("agents.orchestrator.get_last_successful_run", return_value=recent_run_at), \
         patch("notifications.router.send_alert", side_effect=capture_alert), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    assert alerts_sent == []


@pytest.mark.asyncio
async def test_old_run_exceeds_threshold_missed_alert_sent(tmp_db: Path) -> None:
    """Last run 10 days ago (exceeds 7-day threshold) → alert sent with count and timestamp."""
    alerts_sent: list[str] = []

    async def capture_alert(message: str, level: str = "warning") -> None:
        alerts_sent.append(message)

    old_run_at = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()

    with patch("agents.orchestrator.get_last_successful_run", return_value=old_run_at), \
         patch("notifications.router.send_alert", side_effect=capture_alert), \
         patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_OK), \
         patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    assert len(alerts_sent) == 1
    assert "missed" in alerts_sent[0].lower()
    # 10 days / (7 days / 3 runs per week) = ~4.3 → 4 missed runs
    assert "4" in alerts_sent[0]
    assert old_run_at in alerts_sent[0]


@pytest.mark.asyncio
async def test_degraded_balance_api_run_continues(tmp_db: Path) -> None:
    """Apify API unreachable during balance check → run continues (degraded mode)."""
    with patch("startup_check.check_apify_balance", new_callable=AsyncMock, return_value=BALANCE_DEGRADED), \
         patch("agents.careers_agent.run", new_callable=AsyncMock, return_value=[]) as mock_careers, \
         patch("agents.linkedin_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("agents.job_boards_agent.run", new_callable=AsyncMock, return_value=[]), \
         patch("notifications.router.send_alert", new_callable=AsyncMock), \
         patch("scrapers.playwright_scraper.close_browser", new_callable=AsyncMock), \
         patch("agents.orchestrator.write_run", return_value=1):
        from agents.orchestrator import run as orch_run
        summary = await orch_run(db_path=tmp_db)

    assert summary.status == "success"
    mock_careers.assert_called_once()


# ── ILS-020: Bug fixes from June 17th production logs ─────────────────────

def test_check_missed_runs_handles_naive_datetime() -> None:
    """_check_missed_runs must not raise when last_run_at is a tz-naive ISO string.

    Production bug (Jun 17): TypeError when subtracting naive from aware datetime.
    Guard: if last_dt.tzinfo is None, replace with UTC.
    """
    from agents.orchestrator import _check_missed_runs

    naive_ts = (datetime.now(timezone.utc) - timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%S")
    settings = {"schedule": {"run_days": ["sunday", "tuesday", "thursday"]},
                "expiry": {"missed_runs_threshold": 3}}
    with patch("agents.orchestrator.get_last_successful_run", return_value=naive_ts):
        missed, _ = _check_missed_runs(None, settings)  # type: ignore[arg-type]
    assert missed == 0


def test_check_missed_runs_handles_aware_datetime() -> None:
    """_check_missed_runs works with the normal case: tz-aware ISO string from isoformat()."""
    from agents.orchestrator import _check_missed_runs

    aware_ts = (datetime.now(timezone.utc) - timedelta(hours=20)).isoformat()
    settings = {"schedule": {"run_days": ["sunday", "tuesday", "thursday"]},
                "expiry": {"missed_runs_threshold": 3}}
    with patch("agents.orchestrator.get_last_successful_run", return_value=aware_ts):
        missed, _ = _check_missed_runs(None, settings)  # type: ignore[arg-type]
    assert missed == 0
