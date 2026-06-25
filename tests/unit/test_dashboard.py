"""Tests for ILS-012 dashboard data functions and smoke test for the display."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

import ui.dashboard  # ensure module is loaded so ui.dashboard.* patches bind correctly
from main import app
from storage.db import init_db, write_run
from storage.exporter import get_last_run_cost, get_last_run_sources, get_recent_runs

runner = CliRunner()


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    db = tmp_path / "test.db"
    init_db(db)
    return db


def _write_run(tmp_db: Path, status: str, sources: dict, cost: dict, **kwargs) -> None:
    write_run(
        {
            "started_at": kwargs.get("started_at", "2026-06-25T08:00:00+00:00"),
            "completed_at": kwargs.get("completed_at", "2026-06-25T08:30:00+00:00"),
            "jobs_found": kwargs.get("jobs_found", 120),
            "jobs_new": kwargs.get("jobs_new", 32),
            "jobs_expired": 0,
            "errors": kwargs.get("errors", 0),
            "status": status,
            "estimated_cost": json.dumps(cost) if cost else None,
            "sources_summary": json.dumps(sources) if sources else None,
        },
        tmp_db,
    )


# ── get_last_run_sources ──────────────────────────────────────────────────────

def test_get_last_run_sources_empty_db(tmp_db: Path) -> None:
    """No runs → returns empty dict."""
    assert get_last_run_sources(tmp_db) == {}


def test_get_last_run_sources_returns_latest(tmp_db: Path) -> None:
    """Returns sources_summary from the most recent successful run."""
    _write_run(tmp_db, "success", {"linkedin": 42, "careers_page": 12}, {})
    assert get_last_run_sources(tmp_db) == {"linkedin": 42, "careers_page": 12}


def test_get_last_run_sources_skips_failed_runs(tmp_db: Path) -> None:
    """Failed runs are ignored; falls back to the last successful run."""
    _write_run(tmp_db, "success", {"linkedin": 30}, {}, started_at="2026-06-21T08:00:00+00:00")
    _write_run(tmp_db, "failed", {"linkedin": 0}, {}, started_at="2026-06-25T08:00:00+00:00")
    assert get_last_run_sources(tmp_db) == {"linkedin": 30}


# ── get_last_run_cost ─────────────────────────────────────────────────────────

def test_get_last_run_cost_empty_db(tmp_db: Path) -> None:
    """No runs → returns empty dict."""
    assert get_last_run_cost(tmp_db) == {}


def test_get_last_run_cost_returns_latest(tmp_db: Path) -> None:
    """Returns estimated_cost from the most recent successful run."""
    cost = {"apify": 0.048, "claude": 0.002, "total": 0.050}
    _write_run(tmp_db, "success", {}, cost)
    assert get_last_run_cost(tmp_db) == cost


# ── get_recent_runs ───────────────────────────────────────────────────────────

def test_get_recent_runs_empty_db(tmp_db: Path) -> None:
    """No runs → returns empty list."""
    assert get_recent_runs(db_path=tmp_db) == []


def test_get_recent_runs_returns_newest_first(tmp_db: Path) -> None:
    """Returns up to limit runs ordered newest first."""
    _write_run(tmp_db, "success", {}, {}, started_at="2026-06-21T08:00:00+00:00", jobs_found=100, jobs_new=20)
    _write_run(tmp_db, "success", {}, {}, started_at="2026-06-25T08:00:00+00:00", jobs_found=120, jobs_new=32)
    rows = get_recent_runs(db_path=tmp_db)
    assert len(rows) == 2
    assert rows[0]["jobs_found"] == 120  # newest first
    assert rows[1]["jobs_found"] == 100


def test_get_recent_runs_respects_limit(tmp_db: Path) -> None:
    """limit parameter caps the result count."""
    for i in range(7):
        _write_run(
            tmp_db, "success", {}, {},
            started_at=f"2026-06-{10 + i:02d}T08:00:00+00:00",
            jobs_found=i * 10,
        )
    rows = get_recent_runs(limit=5, db_path=tmp_db)
    assert len(rows) == 5


# ── dashboard smoke test ──────────────────────────────────────────────────────

def test_dashboard_show_renders_without_error() -> None:
    """Dashboard command runs without exception; all three new sections are present."""
    with (
        patch("ui.dashboard.get_jobs_for_dashboard", return_value=[]),
        patch("ui.dashboard.get_status_counts", return_value={}),
        patch(
            "ui.dashboard.get_run_stats",
            return_value={"runs": 5, "total_found": 200, "total_new": 40, "total_errors": 0},
        ),
        patch(
            "ui.dashboard.get_last_run_sources",
            return_value={"linkedin": 42, "careers_page": 12},
        ),
        patch(
            "ui.dashboard.get_last_run_cost",
            return_value={"apify": 0.048, "claude": 0.002, "total": 0.050},
        ),
        patch(
            "ui.dashboard.get_recent_runs",
            return_value=[
                {
                    "started_at": "2026-06-25T08:00:00+00:00",
                    "jobs_found": 120,
                    "jobs_new": 32,
                    "errors": 0,
                    "status": "success",
                },
            ],
        ),
    ):
        result = runner.invoke(app, ["dashboard"])

    assert result.exit_code == 0
    assert "Last run" in result.output
    assert "Run trend" in result.output
    assert "linkedin" in result.output
    assert "0.048" in result.output
