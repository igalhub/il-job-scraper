"""
CLI tests — verify commands can be invoked without crashing.
Functions are mocked at the module level to avoid DB/network dependency.
"""
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock

import pytest
from typer.testing import CliRunner

from main import app

runner = CliRunner()


def test_list_companies_runs() -> None:
    result = runner.invoke(app, ["list-companies"])
    assert result.exit_code == 0
    assert "monday.com" in result.output


def test_stats_runs() -> None:
    mock_stats = {"runs": 5, "total_found": 200, "total_new": 40, "total_errors": 2}
    with patch("storage.exporter.get_run_stats", return_value=mock_stats):
        result = runner.invoke(app, ["stats", "--period", "7d"])
    assert result.exit_code == 0
    assert "Stats" in result.output
    assert "200" in result.output


def test_diff_runs_with_no_jobs() -> None:
    with patch("storage.exporter.get_new_jobs", return_value=[]):
        result = runner.invoke(app, ["diff"])
    assert result.exit_code == 0
    assert "No new jobs" in result.output


def test_diff_runs_with_jobs() -> None:
    jobs = [
        {"title": "DevOps Engineer", "company": "monday.com",
         "job_url": "https://monday.com/jobs/1", "rank_score": 0.85},
    ]
    with patch("storage.exporter.get_new_jobs", return_value=jobs):
        result = runner.invoke(app, ["diff"])
    assert result.exit_code == 0
    assert "DevOps Engineer" in result.output


def test_mark_invalid_status() -> None:
    result = runner.invoke(app, ["mark", "--job-id", "1", "--status", "banana"])
    assert result.exit_code != 0


def test_mark_valid_status() -> None:
    with patch("storage.db.update_job_status") as mock_update:
        result = runner.invoke(app, ["mark", "--job-id", "42", "--status", "applied"])
    assert result.exit_code == 0
    assert "applied" in result.output
    mock_update.assert_called_once_with(42, "applied")


def test_cleanup_runs() -> None:
    with patch("storage.db.cleanup_old_descriptions", return_value=5) as mock_clean:
        result = runner.invoke(app, ["cleanup", "--older-than", "60d"])
    assert result.exit_code == 0
    assert "5" in result.output


def test_migrate_linkedin_urls_runs() -> None:
    mock_result = {"scanned": 3, "updated": 2, "merged": 1}
    with patch("storage.db.migrate_linkedin_urls", return_value=mock_result) as mock_migrate:
        result = runner.invoke(app, ["migrate-linkedin-urls"])
    assert result.exit_code == 0
    assert "3" in result.output
    assert "2" in result.output
    assert "1" in result.output
    mock_migrate.assert_called_once_with()


def test_migrate_linkedin_urls_reports_nothing_to_migrate() -> None:
    mock_result = {"scanned": 0, "updated": 0, "merged": 0}
    with patch("storage.db.migrate_linkedin_urls", return_value=mock_result):
        result = runner.invoke(app, ["migrate-linkedin-urls"])
    assert result.exit_code == 0
    assert "Nothing to migrate" in result.output


def test_telegram_test_ok() -> None:
    with patch("notifications.router.send_test_ping", new_callable=AsyncMock, return_value=True):
        result = runner.invoke(app, ["telegram", "--test"])
    assert result.exit_code == 0
    assert "OK" in result.output


def test_telegram_test_fail() -> None:
    with patch("notifications.router.send_test_ping", new_callable=AsyncMock, return_value=False):
        result = runner.invoke(app, ["telegram", "--test"])
    assert result.exit_code == 0
    assert "FAIL" in result.output


def test_export_runs() -> None:
    with patch("storage.exporter.export_csv", return_value=Path("exports/il_jobs_test.csv")):
        result = runner.invoke(app, ["export", "--output", "/tmp/test_export"])
    assert result.exit_code == 0
    assert "il_jobs_test.csv" in result.output


def test_tailor_missing_profile_exits_cleanly() -> None:
    """No config/profile.yaml → exit code 1"""
    fake_job = {
        "id": 42, "title": "DevOps Engineer", "company_name": "Acme",
        "job_url": "https://acme.com/jobs/42", "raw_description": "some description",
    }
    with patch("storage.db.get_job_by_id", return_value=fake_job), \
         patch("agents.analyser_agent._load_profile", side_effect=SystemExit(1)):
        result = runner.invoke(app, ["tailor", "--job-id", "42"])
    assert result.exit_code == 1


def test_tailor_job_id_not_found_exits_cleanly() -> None:
    """--job-id 9999 not in DB → exit code 1"""
    with patch("storage.db.get_job_by_id", return_value=None):
        result = runner.invoke(app, ["tailor", "--job-id", "9999"])
    assert result.exit_code == 1


def test_tailor_open_flag_calls_xdg_open() -> None:
    """--open flag → subprocess.Popen called with xdg-open after generation"""
    fake_path = Path("analyses/job_42_Acme_DevOps.docx")
    with patch("agents.analyser_agent.run", new_callable=AsyncMock, return_value=fake_path), \
         patch("subprocess.Popen") as mock_popen:
        result = runner.invoke(app, ["tailor", "--job-id", "42", "--open"])
    assert result.exit_code == 0
    mock_popen.assert_called_once()
    assert mock_popen.call_args[0][0][0] == "xdg-open"


def test_tailor_open_flag_filenotfounderror_warns() -> None:
    """--open flag: xdg-open absent → warning printed to stderr, exit code still 0"""
    fake_path = Path("analyses/job_42_Acme_DevOps.docx")
    with patch("agents.analyser_agent.run", new_callable=AsyncMock, return_value=fake_path), \
         patch("subprocess.Popen", side_effect=FileNotFoundError("xdg-open not found")):
        result = runner.invoke(app, ["tailor", "--job-id", "42", "--open"])
    assert result.exit_code == 0
    assert "xdg-open" in result.output.lower() or "xdg-open" in (result.stderr or "").lower()
