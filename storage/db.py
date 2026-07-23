import sqlite3
import time
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DB_PATH = Path("data/il-job-scraper.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id                   INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL UNIQUE,
    careers_url          TEXT,
    linkedin_slug        TEXT,
    industry             TEXT,
    size_range           TEXT,
    scraper              TEXT DEFAULT 'full',
    consecutive_failures INTEGER DEFAULT 0,
    auto_discovered      BOOLEAN DEFAULT 0,
    active               BOOLEAN DEFAULT 1,
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jobs (
    id               INTEGER PRIMARY KEY,
    company_id       INTEGER REFERENCES companies(id),
    title            TEXT NOT NULL,
    normalized_title TEXT,
    role_category    TEXT,
    seniority        TEXT,
    location_raw     TEXT,
    city             TEXT,
    region           TEXT,
    country          TEXT DEFAULT 'Israel',
    work_mode        TEXT,
    geo_confirmed    BOOLEAN DEFAULT 0,
    job_url          TEXT UNIQUE,
    source           TEXT,
    posted_date      TEXT,
    scraped_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_run_id INTEGER,
    is_new           BOOLEAN DEFAULT 1,
    active           BOOLEAN DEFAULT 1,
    relevance_score  REAL,
    rank_score       REAL,
    status           TEXT DEFAULT 'new',
    status_updated   TIMESTAMP,
    raw_description  TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    id               INTEGER PRIMARY KEY,
    started_at       TIMESTAMP,
    completed_at     TIMESTAMP,
    jobs_found       INTEGER,
    jobs_new         INTEGER,
    jobs_expired     INTEGER DEFAULT 0,
    errors           INTEGER,
    status           TEXT,
    estimated_cost   TEXT,
    sources_summary  TEXT
);

CREATE TABLE IF NOT EXISTS contacts (
    id               INTEGER PRIMARY KEY,
    company_id       INTEGER REFERENCES companies(id),
    full_name        TEXT,
    title            TEXT,
    linkedin_url     TEXT UNIQUE,
    role_category    TEXT,
    scraped_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    outreach_drafted BOOLEAN DEFAULT 0
);

CREATE TABLE IF NOT EXISTS outreach_drafts (
    id           INTEGER PRIMARY KEY,
    contact_id   INTEGER REFERENCES contacts(id),
    draft_text   TEXT,
    language     TEXT DEFAULT 'english',
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    used         BOOLEAN DEFAULT 0
);
"""


def _retry(fn, *args, attempts: int = 5, delay_ms: int = 500, **kwargs):
    """Retry a DB operation on OperationalError (e.g. SQLite locked)."""
    for attempt in range(attempts):
        try:
            return fn(*args, **kwargs)
        except sqlite3.OperationalError as e:
            if attempt < attempts - 1:
                logger.warning("DB locked (attempt %d/%d): %s", attempt + 1, attempts, e)
                time.sleep(delay_ms / 1000)
            else:
                raise


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        _retry(conn.executescript, SCHEMA)
        conn.commit()
        logger.info("Database initialised at %s", db_path)
    finally:
        conn.close()


def verify_db_write(db_path: Path = DB_PATH) -> bool:
    """INSERT a dummy run row and immediately DELETE it. Returns True on success."""
    conn = get_connection(db_path)
    try:
        cursor = _retry(
            conn.execute,
            "INSERT INTO runs (started_at, status) VALUES (datetime('now'), 'startup_check')",
        )
        conn.commit()
        _retry(conn.execute, "DELETE FROM runs WHERE id = ?", (cursor.lastrowid,))
        conn.commit()
        return True
    except Exception as e:
        logger.error("DB write test failed: %s", e)
        return False
    finally:
        conn.close()


def seed_companies(companies: list[dict], db_path: Path = DB_PATH) -> None:
    """Insert companies from config if not already present (idempotent by name)."""
    conn = get_connection(db_path)
    try:
        for company in companies:
            _retry(
                conn.execute,
                """
                INSERT OR IGNORE INTO companies
                    (name, careers_url, linkedin_slug, scraper)
                VALUES (?, ?, ?, ?)
                """,
                (
                    company.get("name"),
                    company.get("careers_url"),
                    company.get("linkedin_slug"),
                    company.get("scraper", "full"),
                ),
            )
        conn.commit()
        logger.info("Seeded %d companies", len(companies))
    finally:
        conn.close()


def upsert_job(job: dict, db_path: Path = DB_PATH) -> bool:
    """Insert a job row. Returns True if inserted (new), False if already existed."""
    conn = get_connection(db_path)
    try:
        cursor = _retry(
            conn.execute,
            """
            INSERT OR IGNORE INTO jobs
                (company_id, title, normalized_title, role_category, seniority,
                 location_raw, city, region, country, work_mode, geo_confirmed,
                 job_url, source, posted_date, last_seen_run_id,
                 is_new, active, relevance_score, rank_score, raw_description)
            VALUES
                (:company_id, :title, :normalized_title, :role_category, :seniority,
                 :location_raw, :city, :region, :country, :work_mode, :geo_confirmed,
                 :job_url, :source, :posted_date, :last_seen_run_id,
                 1, 1, :relevance_score, :rank_score, :raw_description)
            """,
            job,
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def update_job_score(job_url: str, relevance_score: float, rank_score: float,
                     db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        _retry(
            conn.execute,
            "UPDATE jobs SET relevance_score = ?, rank_score = ? WHERE job_url = ?",
            (relevance_score, rank_score, job_url),
        )
        conn.commit()
    finally:
        conn.close()


def mark_job_seen(job_url: str, run_id: int, db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        _retry(
            conn.execute,
            "UPDATE jobs SET last_seen_run_id = ?, is_new = 0 WHERE job_url = ?",
            (run_id, job_url),
        )
        conn.commit()
    finally:
        conn.close()


def expire_stale_jobs(current_run_id: int, threshold: int = 3,
                      db_path: Path = DB_PATH) -> int:
    """Set active=0 on jobs not seen in the last `threshold` consecutive runs."""
    conn = get_connection(db_path)
    try:
        cursor = _retry(
            conn.execute,
            """
            UPDATE jobs SET active = 0, status = 'expired'
            WHERE active = 1
              AND (last_seen_run_id IS NULL OR last_seen_run_id < ?)
            """,
            (current_run_id - threshold,),
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def write_run(run: dict, db_path: Path = DB_PATH) -> int:
    """Insert a run record and return its id."""
    conn = get_connection(db_path)
    try:
        cursor = _retry(
            conn.execute,
            """
            INSERT INTO runs
                (started_at, completed_at, jobs_found, jobs_new, jobs_expired,
                 errors, status, estimated_cost, sources_summary)
            VALUES
                (:started_at, :completed_at, :jobs_found, :jobs_new, :jobs_expired,
                 :errors, :status, :estimated_cost, :sources_summary)
            """,
            run,
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_job_by_id(job_id: int, db_path: Path = DB_PATH) -> dict | None:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT j.id, j.title, c.name AS company_name,
                   j.job_url, j.raw_description,
                   j.role_category, j.city, j.work_mode, j.relevance_score
            FROM jobs j LEFT JOIN companies c ON j.company_id = c.id
            WHERE j.id = ?
            """,
            (job_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_existing_relevance_scores(urls: list[str], db_path: Path = DB_PATH) -> dict[str, float]:
    """Return {job_url: relevance_score} for every url already present in the DB."""
    if not urls:
        return {}
    conn = get_connection(db_path)
    try:
        placeholders = ",".join("?" * len(urls))
        rows = conn.execute(
            f"SELECT job_url, relevance_score FROM jobs WHERE job_url IN ({placeholders})",
            urls,
        ).fetchall()
        return {row["job_url"]: row["relevance_score"] for row in rows}
    finally:
        conn.close()


def get_company_id(name: str, db_path: Path = DB_PATH) -> int | None:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT id FROM companies WHERE name = ?", (name,)
        ).fetchone()
        return row["id"] if row else None
    finally:
        conn.close()


def increment_company_failures(company_name: str, db_path: Path = DB_PATH) -> int:
    """Increment failure counter. Auto-flips to linkedin_only at 3. Returns new count."""
    conn = get_connection(db_path)
    try:
        _retry(
            conn.execute,
            "UPDATE companies SET consecutive_failures = consecutive_failures + 1 WHERE name = ?",
            (company_name,),
        )
        conn.commit()
        row = conn.execute(
            "SELECT consecutive_failures FROM companies WHERE name = ?", (company_name,)
        ).fetchone()
        failures = row["consecutive_failures"] if row else 0
        if failures >= 3:
            _retry(
                conn.execute,
                "UPDATE companies SET scraper = 'linkedin_only' WHERE name = ?",
                (company_name,),
            )
            conn.commit()
            logger.warning(
                "Company '%s' reached %d failures — auto-set to linkedin_only",
                company_name, failures,
            )
        return failures
    finally:
        conn.close()


def reset_company_failures(company_name: str, db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        _retry(
            conn.execute,
            "UPDATE companies SET consecutive_failures = 0 WHERE name = ?",
            (company_name,),
        )
        conn.commit()
    finally:
        conn.close()


def get_degraded_companies(threshold: int = 3, db_path: Path = DB_PATH) -> list[str]:
    """Names of companies at or above `threshold` consecutive careers-page scrape
    failures. Reporting only — does not affect scraping eligibility (ILS-030:
    config/companies.yaml remains the sole source of truth for that)."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM companies WHERE consecutive_failures >= ? ORDER BY name",
            (threshold,),
        ).fetchall()
        return [row["name"] for row in rows]
    finally:
        conn.close()


def update_job_status(job_id: int, status: str, db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        _retry(
            conn.execute,
            "UPDATE jobs SET status = ?, status_updated = datetime('now') WHERE id = ?",
            (status, job_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_last_successful_run(db_path: Path = DB_PATH) -> str | None:
    """Return started_at of the most recent successful run, or None if no successful run exists."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT started_at FROM runs WHERE status = 'success' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row["started_at"] if row else None
    finally:
        conn.close()


def cleanup_old_descriptions(age_days: int = 60,
                             eligible_statuses: tuple = ("rejected", "expired"),
                             db_path: Path = DB_PATH) -> int:
    conn = get_connection(db_path)
    try:
        placeholders = ",".join("?" * len(eligible_statuses))
        cursor = _retry(
            conn.execute,
            f"""
            UPDATE jobs SET raw_description = NULL
            WHERE raw_description IS NOT NULL
              AND status IN ({placeholders})
              AND julianday('now') - julianday(scraped_at) > ?
            """,
            (*eligible_statuses, age_days),
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def _max_score(a: float | None, b: float | None) -> float | None:
    """max() that treats None as 'no score' instead of crashing or comparing wrong."""
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def migrate_linkedin_urls(db_path: Path = DB_PATH) -> dict:
    """
    One-shot migration for rows written before _normalize_linkedin_url() stripped
    tracking query params (position=, refId=, trackingId=) at write time.

    Only touches rows WHERE source = 'linkedin' AND job_url LIKE '%?%' — never
    Greenhouse/Lever/careers_page URLs. An earlier migration attempt matched on '?'
    alone across all sources and corrupted a job-board source's URLs, which
    legitimately contained query parameters of their own.

    For each matching row: compute the clean URL via _normalize_linkedin_url
    (imported directly from the LinkedIn agent — not duplicated locally). If a row
    with the clean URL already exists, merge relevance_score/rank_score with max()
    on both and drop the duplicate row (never blindly overwrite — an earlier attempt
    used `WHERE relevance_score IS NULL`, which silently discarded a higher score
    when the survivor row already had a lower non-null score). If no conflict,
    update the URL in place.

    The conflict is checked explicitly before acting, so no IntegrityError handling
    is needed. Idempotent — running it again finds zero matching rows and no-ops.

    Meant to be run on demand via `python main.py migrate-linkedin-urls`, NOT on
    every startup — an earlier attempt wired this into app startup and it did a full
    table scan on every boot long after the migration had already completed.

    Returns {"scanned": N, "updated": N, "merged": N}.
    """
    from agents.linkedin_agent import _normalize_linkedin_url

    conn = get_connection(db_path)
    try:
        rows = _retry(
            conn.execute,
            "SELECT id, job_url, relevance_score, rank_score FROM jobs "
            "WHERE source = 'linkedin' AND job_url LIKE '%?%'",
        ).fetchall()

        if not rows:
            logger.info("[migrate-linkedin-urls] No matching rows — nothing to do")
            return {"scanned": 0, "updated": 0, "merged": 0}

        updated = 0
        merged = 0
        for row in rows:
            clean_url = _normalize_linkedin_url(row["job_url"])
            if clean_url == row["job_url"]:
                continue

            existing = _retry(
                conn.execute,
                "SELECT id, relevance_score, rank_score FROM jobs WHERE job_url = ?",
                (clean_url,),
            ).fetchone()

            if existing is not None:
                new_relevance = _max_score(existing["relevance_score"], row["relevance_score"])
                new_rank = _max_score(existing["rank_score"], row["rank_score"])
                _retry(
                    conn.execute,
                    "UPDATE jobs SET relevance_score = ?, rank_score = ? WHERE id = ?",
                    (new_relevance, new_rank, existing["id"]),
                )
                _retry(conn.execute, "DELETE FROM jobs WHERE id = ?", (row["id"],))
                merged += 1
            else:
                _retry(
                    conn.execute,
                    "UPDATE jobs SET job_url = ? WHERE id = ?",
                    (clean_url, row["id"]),
                )
                updated += 1

        conn.commit()
        logger.info(
            "[migrate-linkedin-urls] scanned=%d updated=%d merged=%d",
            len(rows), updated, merged,
        )
        return {"scanned": len(rows), "updated": updated, "merged": merged}
    finally:
        conn.close()
