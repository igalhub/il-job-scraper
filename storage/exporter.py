import csv
import logging
from datetime import datetime, timezone
from pathlib import Path

from storage.db import DB_PATH, get_connection

logger = logging.getLogger(__name__)


def export_csv(output_dir: str = "exports", db_path: Path = DB_PATH) -> Path:
    """Export all active jobs to a timestamped CSV file."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    csv_path = out / f"il_jobs_{ts}.csv"

    conn = get_connection(db_path)
    try:
        rows = conn.execute("""
            SELECT
                j.id, c.name AS company, j.title, j.role_category, j.seniority,
                j.city, j.region, j.work_mode, j.source,
                j.relevance_score, j.rank_score, j.status,
                j.posted_date, j.job_url, j.scraped_at
            FROM jobs j
            LEFT JOIN companies c ON j.company_id = c.id
            WHERE j.active = 1
            ORDER BY j.rank_score DESC
        """).fetchall()
    finally:
        conn.close()

    fieldnames = [
        "id", "company", "title", "role_category", "seniority",
        "city", "region", "work_mode", "source",
        "relevance_score", "rank_score", "status",
        "posted_date", "job_url", "scraped_at",
    ]

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    logger.info("[exporter] Exported %d jobs to %s", len(rows), csv_path)
    return csv_path


def get_new_jobs(db_path: Path = DB_PATH) -> list[dict]:
    """Return jobs marked is_new=1 from the most recent run."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("""
            SELECT
                j.id, c.name AS company, j.title, j.role_category, j.seniority,
                j.city, j.region, j.work_mode, j.source,
                j.relevance_score, j.rank_score, j.status,
                j.posted_date, j.job_url
            FROM jobs j
            LEFT JOIN companies c ON j.company_id = c.id
            WHERE j.is_new = 1 AND j.active = 1
            ORDER BY j.rank_score DESC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_jobs_for_dashboard(
    work_mode: str | None = None,
    region: str | None = None,
    role: str | None = None,
    source: str | None = None,
    score_min: float = 0.0,
    limit: int = 100,
    db_path: Path = DB_PATH,
) -> list[dict]:
    """Return active jobs with optional filters, sorted by rank_score DESC."""
    conn = get_connection(db_path)
    try:
        conditions = ["j.active = 1", "j.relevance_score >= ?"]
        params: list = [score_min]

        if work_mode:
            conditions.append("j.work_mode = ?")
            params.append(work_mode)
        if region:
            conditions.append("j.region = ?")
            params.append(region)
        if role:
            conditions.append("j.role_category = ?")
            params.append(role)
        if source:
            conditions.append("j.source = ?")
            params.append(source)

        where = " AND ".join(conditions)
        rows = conn.execute(f"""
            SELECT
                j.id, c.name AS company, j.title, j.role_category, j.seniority,
                j.city, j.region, j.work_mode, j.source,
                j.relevance_score, j.rank_score, j.status, j.is_new,
                j.posted_date, j.job_url
            FROM jobs j
            LEFT JOIN companies c ON j.company_id = c.id
            WHERE {where}
            ORDER BY j.rank_score DESC
            LIMIT ?
        """, (*params, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_status_counts(db_path: Path = DB_PATH) -> dict[str, int]:
    """Return counts per application status."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("""
            SELECT status, COUNT(*) as cnt FROM jobs
            WHERE active = 1 GROUP BY status
        """).fetchall()
        return {r["status"]: r["cnt"] for r in rows}
    finally:
        conn.close()


def get_run_stats(period_days: int = 30, db_path: Path = DB_PATH) -> dict:
    """Return aggregate run stats for the last N days."""
    conn = get_connection(db_path)
    try:
        row = conn.execute("""
            SELECT
                COUNT(*) AS runs,
                SUM(jobs_found) AS total_found,
                SUM(jobs_new) AS total_new,
                SUM(errors) AS total_errors
            FROM runs
            WHERE started_at >= datetime('now', ?)
        """, (f"-{period_days} days",)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()
