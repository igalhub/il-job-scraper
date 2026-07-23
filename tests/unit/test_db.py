import sqlite3
import tempfile
from pathlib import Path

import pytest

from storage.db import (
    _retry,
    cleanup_old_descriptions,
    expire_stale_jobs,
    get_company_id,
    get_connection,
    get_existing_relevance_scores,
    get_last_successful_run,
    increment_company_failures,
    init_db,
    migrate_linkedin_urls,
    reset_company_failures,
    seed_companies,
    verify_db_write,
    update_job_status,
    upsert_job,
    write_run,
)

SQL_INJECTION_PAYLOAD = "'; DROP TABLE jobs; --"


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
        "source": "greenhouse",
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
        "source": "greenhouse",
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
        "sources_summary": '{"linkedin": 40, "greenhouse": 20}',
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
        VALUES (?, 'Old Job', 'https://acme.com/old', 'greenhouse', 'rejected',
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


# ── migrate_linkedin_urls (Section 6.3(3)) ──────────────────────────────────

def _job(company_id: int, job_url: str, source: str = "linkedin",
          relevance_score: float | None = 0.5, rank_score: float | None = 0.5,
          title: str = "DevOps Engineer") -> dict:
    return {
        "company_id": company_id,
        "title": title,
        "normalized_title": title.lower(),
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "Tel Aviv",
        "city": "Tel Aviv",
        "region": "central",
        "country": "Israel",
        "work_mode": "Hybrid",
        "geo_confirmed": True,
        "job_url": job_url,
        "source": source,
        "posted_date": "2026-06-01",
        "last_seen_run_id": 1,
        "relevance_score": relevance_score,
        "rank_score": rank_score,
        "raw_description": "",
    }


def test_migrate_linkedin_urls_no_matching_rows_is_noop(tmp_db: Path) -> None:
    result = migrate_linkedin_urls(tmp_db)
    assert result == {"scanned": 0, "updated": 0, "merged": 0}


def test_migrate_linkedin_urls_updates_in_place_when_no_conflict(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    dirty_url = "https://www.linkedin.com/jobs/view/111?position=1&trackingId=abc"
    upsert_job(_job(company_id, dirty_url), tmp_db)

    result = migrate_linkedin_urls(tmp_db)

    assert result == {"scanned": 1, "updated": 1, "merged": 0}
    conn = get_connection(tmp_db)
    urls = [r["job_url"] for r in conn.execute("SELECT job_url FROM jobs").fetchall()]
    conn.close()
    assert urls == ["https://www.linkedin.com/jobs/view/111"]


def test_migrate_linkedin_urls_merge_keeps_higher_score_when_existing_row_is_higher(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    clean_url = "https://www.linkedin.com/jobs/view/222"
    dirty_url = "https://www.linkedin.com/jobs/view/222?trackingId=xyz"
    upsert_job(_job(company_id, clean_url, relevance_score=0.9, rank_score=0.95), tmp_db)
    upsert_job(_job(company_id, dirty_url, relevance_score=0.4, rank_score=0.45), tmp_db)

    result = migrate_linkedin_urls(tmp_db)

    assert result == {"scanned": 1, "updated": 0, "merged": 1}
    conn = get_connection(tmp_db)
    rows = conn.execute("SELECT job_url, relevance_score, rank_score FROM jobs").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["job_url"] == clean_url
    assert rows[0]["relevance_score"] == 0.9
    assert rows[0]["rank_score"] == 0.95


def test_migrate_linkedin_urls_merge_keeps_higher_score_when_new_row_is_higher(tmp_db: Path) -> None:
    """Reverse direction: the dirty-URL row has the higher score — an earlier attempt
    (`WHERE relevance_score IS NULL`) silently discarded exactly this case."""
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    clean_url = "https://www.linkedin.com/jobs/view/333"
    dirty_url = "https://www.linkedin.com/jobs/view/333?trackingId=xyz"
    upsert_job(_job(company_id, clean_url, relevance_score=0.3, rank_score=0.35), tmp_db)
    upsert_job(_job(company_id, dirty_url, relevance_score=0.85, rank_score=0.9), tmp_db)

    result = migrate_linkedin_urls(tmp_db)

    assert result == {"scanned": 1, "updated": 0, "merged": 1}
    conn = get_connection(tmp_db)
    rows = conn.execute("SELECT job_url, relevance_score, rank_score FROM jobs").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["job_url"] == clean_url
    assert rows[0]["relevance_score"] == 0.85
    assert rows[0]["rank_score"] == 0.9


def test_migrate_linkedin_urls_leaves_non_linkedin_urls_untouched(tmp_db: Path) -> None:
    """Non-LinkedIn source URLs can legitimately contain '?' (e.g. job-board query
    params) — must never be touched, even though they match the '%?%' pattern.
    Only source='linkedin' rows qualify."""
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    greenhouse_url = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
    upsert_job(_job(company_id, greenhouse_url, source="greenhouse"), tmp_db)

    result = migrate_linkedin_urls(tmp_db)

    assert result == {"scanned": 0, "updated": 0, "merged": 0}
    conn = get_connection(tmp_db)
    urls = [r["job_url"] for r in conn.execute("SELECT job_url FROM jobs").fetchall()]
    conn.close()
    assert urls == [greenhouse_url]


def test_migrate_linkedin_urls_idempotent(tmp_db: Path) -> None:
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    dirty_url = "https://www.linkedin.com/jobs/view/444?position=1"
    upsert_job(_job(company_id, dirty_url), tmp_db)

    first = migrate_linkedin_urls(tmp_db)
    second = migrate_linkedin_urls(tmp_db)

    assert first == {"scanned": 1, "updated": 1, "merged": 0}
    assert second == {"scanned": 0, "updated": 0, "merged": 0}
    conn = get_connection(tmp_db)
    urls = [r["job_url"] for r in conn.execute("SELECT job_url FROM jobs").fetchall()]
    conn.close()
    assert urls == ["https://www.linkedin.com/jobs/view/444"]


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


# ── ILS-036: SQL injection / parameterization regression guards ────────────

def test_upsert_job_title_with_sql_metacharacter_stored_literally(tmp_db: Path) -> None:
    """A scraped title containing a SQL metacharacter must be stored as literal
    text, not executed — the jobs table must survive intact."""
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    company_id = get_company_id("Acme", tmp_db)
    job = {
        "company_id": company_id,
        "title": SQL_INJECTION_PAYLOAD,
        "normalized_title": None,
        "role_category": "devops_engineer",
        "seniority": "mid",
        "location_raw": "Tel Aviv",
        "city": "Tel Aviv",
        "region": "central",
        "country": "Israel",
        "work_mode": "Hybrid",
        "geo_confirmed": False,
        "job_url": "https://acme.com/job/injected",
        "source": "careers_page",
        "posted_date": None,
        "last_seen_run_id": 1,
        "relevance_score": 0.5,
        "rank_score": 0.5,
        "raw_description": None,
    }
    assert upsert_job(job, tmp_db) is True

    conn = get_connection(tmp_db)
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    row = conn.execute(
        "SELECT title FROM jobs WHERE job_url = ?", ("https://acme.com/job/injected",)
    ).fetchone()
    conn.close()

    assert "jobs" in tables  # table must survive — payload was not executed
    assert row["title"] == SQL_INJECTION_PAYLOAD  # stored literally, unmodified


def test_get_company_id_with_sql_metacharacter_returns_none_not_error(tmp_db: Path) -> None:
    """A malicious company name is treated as a literal (non-matching) value, not SQL."""
    seed_companies([{"name": "Acme", "careers_url": None, "linkedin_slug": None, "scraper": "full"}], tmp_db)
    result = get_company_id(SQL_INJECTION_PAYLOAD, tmp_db)
    assert result is None

    conn = get_connection(tmp_db)
    count = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    conn.close()
    assert count == 1  # Acme untouched, no rows dropped/altered


def test_update_job_status_with_sql_metacharacter_stored_literally(tmp_db: Path) -> None:
    """A status value containing a SQL metacharacter is stored literally, not executed."""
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
        "job_url": "https://acme.com/job/status-test",
        "source": "careers_page",
        "posted_date": None,
        "last_seen_run_id": 1,
        "relevance_score": 0.5,
        "rank_score": 0.5,
        "raw_description": None,
    }
    upsert_job(job, tmp_db)

    conn = get_connection(tmp_db)
    job_id = conn.execute(
        "SELECT id FROM jobs WHERE job_url = ?", ("https://acme.com/job/status-test",)
    ).fetchone()["id"]
    conn.close()

    update_job_status(job_id, SQL_INJECTION_PAYLOAD, tmp_db)

    conn = get_connection(tmp_db)
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()

    assert "jobs" in tables
    assert row["status"] == SQL_INJECTION_PAYLOAD


def test_get_existing_relevance_scores_with_sql_metacharacter_url(tmp_db: Path) -> None:
    """A URL list built with dynamic `?` placeholders (get_existing_relevance_scores)
    treats a malicious URL as a literal lookup value, not as SQL."""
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
        "job_url": "https://acme.com/job/normal",
        "source": "careers_page",
        "posted_date": None,
        "last_seen_run_id": 1,
        "relevance_score": 0.7,
        "rank_score": 0.7,
        "raw_description": None,
    }
    upsert_job(job, tmp_db)

    malicious_url = SQL_INJECTION_PAYLOAD
    result = get_existing_relevance_scores(["https://acme.com/job/normal", malicious_url], tmp_db)

    conn = get_connection(tmp_db)
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()

    assert "jobs" in tables
    assert result == {"https://acme.com/job/normal": 0.7}  # malicious url simply doesn't match


# ── ILS-037: SQLite lock retry regression guard ─────────────────────────────

def test_retry_succeeds_after_transient_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    """CLAUDE.md: SQLite lock → retry 5x with 500ms backoff. A transient lock that
    clears within the retry budget must succeed, without exhausting all 5 attempts."""
    sleep_calls: list = []
    monkeypatch.setattr("storage.db.time.sleep", lambda s: sleep_calls.append(s))

    call_count = {"n": 0}

    def flaky():
        call_count["n"] += 1
        if call_count["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    result = _retry(flaky)

    assert result == "ok"
    assert call_count["n"] == 3
    assert sleep_calls == [0.5, 0.5]  # 500ms backoff, once between each retry


def test_retry_attempts_exactly_5_then_reraises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A permanently locked DB must retry exactly 5 times (not fewer, not more) and
    re-raise — never silently swallow the failure."""
    sleep_calls: list = []
    monkeypatch.setattr("storage.db.time.sleep", lambda s: sleep_calls.append(s))

    call_count = {"n": 0}

    def always_locked():
        call_count["n"] += 1
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError):
        _retry(always_locked)

    assert call_count["n"] == 5
    assert len(sleep_calls) == 4  # sleeps only between attempts, not after the final failure
    assert all(s == 0.5 for s in sleep_calls)
