import sqlite3
import tempfile
from pathlib import Path

import pytest

from storage.db import (
    cleanup_old_descriptions,
    expire_stale_jobs,
    get_company_id,
    get_connection,
    get_existing_relevance_scores,
    get_last_successful_run,
    increment_company_failures,
    init_db,
    reset_company_failures,
    seed_companies,
    verify_db_write,
    update_job_status,
    upsert_job,
    write_run,
)


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    db = tmp_path / "test.db"
    init_db(db)
    return db


def test_init_db_creates_all_tables(tmp_db: Path) -> None:
    conn = get_connection(tmp_db)
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert {"companies", "jobs", "runs", "contacts", "outreach_drafts"}.issubset(tables)


def test_verify_db_write_returns_true(tmp_db: Path) -> None:
    assert verify_db_write(tmp_db) is True


def test_seed_companies_idempotent(tmp_db: Path) -> None:
    companies = [
        {"name": "Acme", "careers_url": "https://acme.com/jobs", "linkedin_slug": "acme", "scraper": "full"}
    ]
    seed_companies(companies, tmp_db)
    seed_companies(companies, tmp_db)  # second call must not raise or duplicate
    conn = get_connection(tmp_db)
    count = conn.execute("SELECT COUNT(*) FROM companies WHERE name='Acme'").fetchone()[0]
    conn.close()
    assert count == 1


def test_upsert_job_new_returns_true(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "DevOps Engineer",
        "normalized_title": "devops engineer",
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "Tel Aviv",
        "city": "Tel Aviv",
        "region": "central",
        "country": "Israel",
        "work_mode": "Hybrid",
        "geo_confirmed": True,
        "job_url": "https://acme.com/job/1",
        "source": "careers_page",
        "posted_date": "2026-06-01",
        "last_seen_run_id": 1,
        "relevance_score": 0.8,
        "rank_score": 0.85,
        "raw_description": "some description",
    }
    assert upsert_job(job, tmp_db) is True


def test_upsert_job_duplicate_returns_false(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "DevOps Engineer",
        "normalized_title": None,
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "Tel Aviv",
        "city": "Tel Aviv",
        "region": "central",
        "country": "Israel",
        "work_mode": "Hybrid",
        "geo_confirmed": False,
        "job_url": "https://acme.com/job/dup",
        "source": "careers_page",
        "posted_date": None,
        "last_seen_run_id": 1,
        "relevance_score": 0.5,
        "rank_score": 0.5,
        "raw_description": "",
    }
    assert upsert_job(job, tmp_db) is True
    assert upsert_job(job, tmp_db) is False


def test_expire_stale_jobs(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "Old Job",
        "normalized_title": None,
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "",
        "city": "",
        "region": "other",
        "country": "Israel",
        "work_mode": "Unknown",
        "geo_confirmed": False,
        "job_url": "https://acme.com/job/old",
        "source": "alljobs",
        "posted_date": None,
        "last_seen_run_id": 1,  # last seen at run 1
        "relevance_score": 0.5,
        "rank_score": 0.5,
        "raw_description": "",
    }
    upsert_job(job, tmp_db)
    # current run is 5; threshold is 3 → job (last seen run 1) should expire
    expired = expire_stale_jobs(current_run_id=5, threshold=3, db_path=tmp_db)
    assert expired == 1
    conn = get_connection(tmp_db)
    row = conn.execute("SELECT active, status FROM jobs WHERE job_url='https://acme.com/job/old'").fetchone()
    conn.close()
    assert row["active"] == 0
    assert row["status"] == "expired"


def test_expire_stale_jobs_keeps_recent(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "Recent Job",
        "normalized_title": None,
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "",
        "city": "",
        "region": "other",
        "country": "Israel",
        "work_mode": "Unknown",
        "geo_confirmed": False,
        "job_url": "https://acme.com/job/recent",
        "source": "alljobs",
        "posted_date": None,
        "last_seen_run_id": 4,  # last seen at run 4 — within threshold
        "relevance_score": 0.5,
        "rank_score": 0.5,
        "raw_description": "",
    }
    upsert_job(job, tmp_db)
    expired = expire_stale_jobs(current_run_id=5, threshold=3, db_path=tmp_db)
    assert expired == 0


def test_write_run_returns_id(tmp_db: Path) -> None:
    run = {
        "started_at": "2026-06-17 08:00:00",
        "completed_at": "2026-06-17 08:04:00",
        "jobs_found": 100,
        "jobs_new": 20,
        "jobs_expired": 2,
        "errors": 1,
        "status": "success",
        "estimated_cost": '{"apify": 0.048, "claude": 0.002}',
        "sources_summary": '{"linkedin": 40, "alljobs": 20}',
    }
    run_id = write_run(run, tmp_db)
    assert isinstance(run_id, int)
    assert run_id > 0


def test_increment_company_failures_auto_flips(tmp_db: Path) -> None:
    seed_companies([{"name": "Flaky Corp", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    for _ in range(3):
        failures = increment_company_failures("Flaky Corp", tmp_db)
    assert failures == 3
    conn = get_connection(tmp_db)
    row = conn.execute("SELECT scraper FROM companies WHERE name='Flaky Corp'").fetchone()
    conn.close()
    assert row["scraper"] == "linkedin_only"


def test_reset_company_failures(tmp_db: Path) -> None:
    seed_companies([{"name": "Flaky Corp", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    increment_company_failures("Flaky Corp", tmp_db)
    reset_company_failures("Flaky Corp", tmp_db)
    conn = get_connection(tmp_db)
    row = conn.execute("SELECT consecutive_failures FROM companies WHERE name='Flaky Corp'").fetchone()
    conn.close()
    assert row["consecutive_failures"] == 0


def test_update_job_status(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "SRE",
        "normalized_title": None,
        "role_category": "sre",
        "seniority": "mid",
        "location_raw": "",
        "city": "",
        "region": "other",
        "country": "Israel",
        "work_mode": "Unknown",
        "geo_confirmed": False,
        "job_url": "https://acme.com/job/sre1",
        "source": "linkedin",
        "posted_date": None,
        "last_seen_run_id": 1,
        "relevance_score": 0.7,
        "rank_score": 0.72,
        "raw_description": "",
    }
    upsert_job(job, tmp_db)
    conn = get_connection(tmp_db)
    job_id = conn.execute("SELECT id FROM jobs WHERE job_url='https://acme.com/job/sre1'").fetchone()["id"]
    conn.close()
    update_job_status(job_id, "applied", tmp_db)
    conn = get_connection(tmp_db)
    row = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
    conn.close()
    assert row["status"] == "applied"


def test_cleanup_old_descriptions(tmp_db: Path) -> None:
    conn = get_connection(tmp_db)
    conn.execute("""
        INSERT INTO companies (name, scraper) VALUES ('Acme', 'full')
    """)
    conn.commit()
    company_id = conn.execute("SELECT id FROM companies WHERE name='Acme'").fetchone()["id"]
    conn.execute("""
        INSERT INTO jobs (company_id, title, job_url, source, status, raw_description,
                          scraped_at, last_seen_run_id)
        VALUES (?, 'Old Job', 'https://acme.com/old', 'alljobs', 'rejected',
                'some big description',
                datetime('now', '-70 days'), 1)
    """, (company_id,))
    conn.commit()
    conn.close()
    cleaned = cleanup_old_descriptions(age_days=60, db_path=tmp_db)
    assert cleaned == 1
    conn = get_connection(tmp_db)
    row = conn.execute("SELECT raw_description FROM jobs WHERE job_url='https://acme.com/old'").fetchone()
    conn.close()
    assert row["raw_description"] is None


def test_get_existing_relevance_scores_returns_stored_scores(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": "DevOps Engineer",
        "normalized_title": "devops engineer",
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "Tel Aviv",
        "city": "Tel Aviv",
        "region": "central",
        "country": "Israel",
        "work_mode": "Hybrid",
        "geo_confirmed": True,
        "job_url": "https://acme.com/job/scored",
        "source": "careers_page",
        "posted_date": "2026-06-01",
        "last_seen_run_id": 1,
        "relevance_score": 0.9,
        "rank_score": 0.95,
        "raw_description": "some description",
    }
    upsert_job(job, tmp_db)
    result = get_existing_relevance_scores(["https://acme.com/job/scored"], tmp_db)
    assert result == {"https://acme.com/job/scored": 0.9}


def test_get_existing_relevance_scores_empty_for_unknown_urls(tmp_db: Path) -> None:
    result = get_existing_relevance_scores(["https://nowhere.com/job/99"], tmp_db)
    assert result == {}


def test_get_existing_relevance_scores_empty_input(tmp_db: Path) -> None:
    assert get_existing_relevance_scores([], tmp_db) == {}


def test_get_last_successful_run_returns_none_on_empty_db(tmp_db: Path) -> None:
    """Fresh DB with no runs → returns None."""
    assert get_last_successful_run(tmp_db) is None


def test_get_last_successful_run_returns_most_recent_success(tmp_db: Path) -> None:
    """Most recent successful run's started_at is returned; failed runs are ignored."""
    write_run({
        "started_at": "2026-06-01T08:00:00+00:00",
        "completed_at": "2026-06-01T08:30:00+00:00",
        "jobs_found": 10, "jobs_new": 5, "jobs_expired": 0, "errors": 0,
        "status": "failed",
        "estimated_cost": None, "sources_summary": "{}",
    }, tmp_db)
    write_run({
        "started_at": "2026-06-03T08:00:00+00:00",
        "completed_at": "2026-06-03T08:28:00+00:00",
        "jobs_found": 12, "jobs_new": 3, "jobs_expired": 0, "errors": 0,
        "status": "success",
        "estimated_cost": None, "sources_summary": "{}",
    }, tmp_db)
    result = get_last_successful_run(tmp_db)
    assert result == "2026-06-03T08:00:00+00:00"
