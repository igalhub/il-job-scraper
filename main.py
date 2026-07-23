import asyncio
from pathlib import Path
from typing import Optional

import httpx
import typer
from dotenv import load_dotenv

load_dotenv()

from logging_config import setup_logging

setup_logging()

app = typer.Typer(help="IL Job Scraper — automated Israeli Hi-Tech job intelligence")


# ── init ──────────────────────────────────────────────────────────────────

@app.command()
def init(
    skip_playwright: bool = typer.Option(False, "--skip-playwright"),
) -> None:
    """Initialise DB and run all startup checks."""
    from startup_check import check_and_exit
    check_and_exit(skip_playwright=skip_playwright)


# ── run ───────────────────────────────────────────────────────────────────

@app.command()
def run(
    dry_run: bool = typer.Option(False, "--dry-run", help="Scrape but don't write to DB"),
    company: Optional[str] = typer.Option(None, "--company", help="Single company name"),
    agent: Optional[str] = typer.Option(None, "--agent", help="careers | linkedin | boards"),
    dashboard: bool = typer.Option(False, "--dashboard", help="Show dashboard after run"),
) -> None:
    """Run the full pipeline (or filtered subset)."""
    from agents.orchestrator import run as orchestrator_run
    summary = asyncio.run(
        orchestrator_run(dry_run=dry_run, single_company=company, single_agent=agent)
    )
    typer.echo(
        f"Run complete: {summary.jobs_new} new jobs | "
        f"{summary.jobs_found} found | status={summary.status}"
    )
    if dashboard:
        from ui.dashboard import show
        show()


# ── dashboard ─────────────────────────────────────────────────────────────

@app.command()
def dashboard(
    work_mode: Optional[str] = typer.Option(None, "--work-mode"),
    region: Optional[str] = typer.Option(None, "--region"),
    role: Optional[str] = typer.Option(None, "--role"),
    source: Optional[str] = typer.Option(None, "--source"),
    score_min: float = typer.Option(0.0, "--score-min"),
) -> None:
    """Show the terminal dashboard with optional filters."""
    from ui.dashboard import show
    show(work_mode=work_mode, region=region, role=role, source=source, score_min=score_min)


# ── diff ──────────────────────────────────────────────────────────────────

@app.command()
def diff() -> None:
    """Show new jobs since the last run."""
    from storage.exporter import get_new_jobs
    jobs = get_new_jobs()
    if not jobs:
        typer.echo("No new jobs since last run.")
        return
    typer.echo(f"{len(jobs)} new jobs:")
    for j in jobs:
        typer.echo(f"  [{j.get('rank_score', 0):.2f}] {j['title']} @ {j['company']} — {j['job_url']}")


# ── stats ─────────────────────────────────────────────────────────────────

@app.command()
def stats(
    period: str = typer.Option("30d", "--period", help="e.g. 7d, 30d, 90d"),
) -> None:
    """Show run statistics for the last N days."""
    from storage.exporter import get_run_stats
    days = int(period.rstrip("d"))
    s = get_run_stats(period_days=days)
    typer.echo(f"Stats (last {days} days):")
    typer.echo(f"  Runs: {s.get('runs', 0)}")
    typer.echo(f"  Jobs found: {s.get('total_found', 0)}")
    typer.echo(f"  Jobs new: {s.get('total_new', 0)}")
    typer.echo(f"  Errors: {s.get('total_errors', 0)}")


# ── mark ──────────────────────────────────────────────────────────────────

@app.command()
def mark(
    job_id: int = typer.Option(..., "--job-id"),
    status: str = typer.Option(..., "--status", help="applied|interviewing|offer|rejected"),
) -> None:
    """Update application status for a job."""
    valid = {"applied", "interviewing", "offer", "rejected"}
    if status not in valid:
        typer.echo(f"Invalid status. Choose from: {valid}", err=True)
        raise typer.Exit(1)
    from storage.db import update_job_status
    update_job_status(job_id, status)
    typer.echo(f"Job {job_id} marked as '{status}'")


# ── export ────────────────────────────────────────────────────────────────

@app.command()
def export(
    output: str = typer.Option("./exports", "--output"),
) -> None:
    """Export active jobs to CSV."""
    from storage.exporter import export_csv
    path = export_csv(output_dir=output)
    typer.echo(f"Exported to {path}")


# ── cleanup ───────────────────────────────────────────────────────────────

@app.command()
def cleanup(
    older_than: str = typer.Option("60d", "--older-than"),
) -> None:
    """Delete raw_description for old rejected/expired jobs to save space."""
    from storage.db import cleanup_old_descriptions
    days = int(older_than.rstrip("d"))
    count = cleanup_old_descriptions(age_days=days)
    typer.echo(f"Cleaned {count} job descriptions older than {days} days.")


# ── backup ────────────────────────────────────────────────────────────────

@app.command()
def backup() -> None:
    """Copy the DB to the backup drive."""
    import shutil
    from datetime import datetime, timezone
    from storage.db import DB_PATH

    db = DB_PATH
    if not db.exists():
        typer.echo(f"DB not found at {db}", err=True)
        raise typer.Exit(1)

    from config.loader import load_settings
    settings = load_settings()
    default_backup = Path.home() / ".il-job-scraper-backup"
    backup_dir = Path(settings.get("backup", {}).get("path", str(default_backup)))

    ts = datetime.now(timezone.utc).strftime("%Y%m%d")
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"il-job-scraper_{ts}.db"
    shutil.copy2(str(db), str(dest))
    size_mb = dest.stat().st_size / (1024 * 1024)
    typer.echo(f"Backup saved: {dest} ({size_mb:.1f} MB)")


# ── verify-greenhouse ─────────────────────────────────────────────────────

@app.command(name="verify-greenhouse")
def verify_greenhouse() -> None:
    """Validate all Greenhouse slugs via the public API."""
    from config.loader import load_companies
    from scrapers.greenhouse import verify_slug

    companies = [c for c in load_companies() if c.get("greenhouse_slug")]
    typer.echo(f"Verifying {len(companies)} Greenhouse slugs...\n")

    async def _run() -> dict[str, bool]:
        import asyncio as _asyncio
        results = {}
        for c in companies:
            slug = c["greenhouse_slug"]
            ok = await verify_slug(slug)
            status = "✓" if ok else "✗"
            typer.echo(f"  {status} {c['name']:30s} ({slug})")
            results[c["name"]] = ok
            await _asyncio.sleep(0.3)
        return results

    results = asyncio.run(_run())
    ok = sum(1 for v in results.values() if v)
    fail = len(results) - ok
    typer.echo(f"\nResults: {ok} OK, {fail} FAILED")
    if fail:
        typer.echo("Failed slugs fall back to LinkedIn automatically.")


# ── verify-lever ──────────────────────────────────────────────────────────

@app.command(name="verify-lever")
def verify_lever() -> None:
    """Validate all Lever slugs via the public API."""
    from config.loader import load_companies
    from scrapers.lever import verify_slug

    companies = [c for c in load_companies() if c.get("lever_slug")]
    typer.echo(f"Verifying {len(companies)} Lever slugs...\n")

    async def _run() -> dict[str, bool]:
        import asyncio as _asyncio
        results = {}
        for c in companies:
            slug = c["lever_slug"]
            ok = await verify_slug(slug)
            status = "✓" if ok else "✗"
            typer.echo(f"  {status} {c['name']:30s} ({slug})")
            results[c["name"]] = ok
            await _asyncio.sleep(0.3)
        return results

    results = asyncio.run(_run())
    ok = sum(1 for v in results.values() if v)
    fail = len(results) - ok
    typer.echo(f"\nResults: {ok} OK, {fail} FAILED")
    if fail:
        typer.echo("Failed slugs fall back to LinkedIn automatically.")


# ── company management ────────────────────────────────────────────────────

@app.command(name="add-company")
def add_company(
    name: str = typer.Option(..., "--name"),
    careers_url: Optional[str] = typer.Option(None, "--careers-url"),
    linkedin_slug: Optional[str] = typer.Option(None, "--linkedin-slug"),
    scraper: str = typer.Option("full", "--scraper"),
) -> None:
    """Add a new company to companies.yaml and seed it into the DB."""
    import yaml
    from config.loader import load_companies
    config_path = Path("config/companies.yaml")
    with open(config_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    existing_names = {c["name"] for c in data.get("companies", [])}
    if name in existing_names:
        typer.echo(f"Company '{name}' already exists.")
        return
    entry: dict = {"name": name, "scraper": scraper}
    if careers_url:
        entry["careers_url"] = careers_url
    if linkedin_slug:
        entry["linkedin_slug"] = linkedin_slug
    data.setdefault("companies", []).append(entry)
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False)
    from storage.db import seed_companies
    seed_companies([entry])
    typer.echo(f"Added company: {name}")


@app.command(name="list-companies")
def list_companies() -> None:
    """List all companies with their scraper mode."""
    from config.loader import load_companies
    companies = load_companies()
    for c in companies:
        mode = c.get("scraper", "full")
        slug = c.get("comeet_slug", "")
        comeet_tag = f" [comeet:{slug}]" if slug else ""
        typer.echo(f"  [{mode:14s}] {c['name']}{comeet_tag}")
    typer.echo(f"\nTotal: {len(companies)} companies")


@app.command(name="set-scraper")
def set_scraper(
    company: str = typer.Option(..., "--company"),
    mode: str = typer.Option(..., "--mode", help="full | linkedin_only"),
) -> None:
    """Annotate a company's scraper mode in the DB (record-keeping only).

    Does NOT affect real scraping eligibility — that's decided solely by
    config/companies.yaml's own `scraper` field (ILS-030). This command exists
    to keep the DB's dashboard/reporting column in sync when you've already
    edited companies.yaml by hand; it has no effect on what actually gets
    scraped on its own.
    """
    from storage.db import get_connection, DB_PATH
    conn = get_connection(DB_PATH)
    conn.execute("UPDATE companies SET scraper = ? WHERE name = ?", (mode, company))
    conn.commit()
    conn.close()
    typer.echo(f"Set {company} scraper to '{mode}' (DB record only — edit config/companies.yaml to change real scraping eligibility)")


# ── probe-ats ─────────────────────────────────────────────────────────────

@app.command(name="probe-ats")
def probe_ats(
    company: Optional[str] = typer.Option(None, "--company", help="Probe a single company by name"),
    all_unconfigured: bool = typer.Option(
        False, "--all-unconfigured",
        help="Probe every company with no greenhouse_slug/lever_slug configured",
    ),
) -> None:
    """Probe Greenhouse/Lever/Ashby for a real ATS board (ILS-047's methodology, packaged — ILS-050).

    Read-only report tool — does NOT write to config/companies.yaml. Any hit found here must be
    confirmed by a human and added to config by hand, per ADR-001's false-positive-risk constraint
    (company-name-to-slug matching is not fully deterministic).
    """
    from config.loader import load_companies
    from scrapers.ats_probe import probe_company, sanity_check_fake_slug_rejected

    if not company and not all_unconfigured:
        typer.echo("Specify --company \"<name>\" or --all-unconfigured.")
        raise typer.Exit(code=1)

    companies = load_companies()
    if company:
        targets = [c for c in companies if c["name"].lower() == company.lower()]
        if not targets:
            typer.echo(f"No company named '{company}' in config/companies.yaml.")
            raise typer.Exit(code=1)
    else:
        targets = [c for c in companies if not c.get("greenhouse_slug") and not c.get("lever_slug")]

    async def _run() -> None:
        sanity = await sanity_check_fake_slug_rejected()
        for platform, ok in sanity.items():
            if not ok:
                typer.echo(
                    f"WARNING: {platform}'s fake-slug sanity check did not behave as expected — "
                    f"results for {platform} in this run may be unreliable.\n"
                )

        async with httpx.AsyncClient(timeout=15) as client:
            for c in targets:
                typer.echo(f"Probing {c['name']}...")
                results = await probe_company(client, c)
                any_hit = False
                for platform, hit in results.items():
                    if hit is None:
                        continue
                    any_hit = True
                    if platform == "ashby":
                        typer.echo(
                            f"  [{hit.confidence:10s}] {platform:10s} slug={hit.slug!r} "
                            f"— confirmed, no scraper support yet ({hit.note})"
                        )
                    else:
                        typer.echo(f"  [{hit.confidence:10s}] {platform:10s} slug={hit.slug!r} ({hit.note})")
                if not any_hit:
                    typer.echo("  no board found")
                typer.echo("")

        typer.echo(
            "Report only — nothing written to config/companies.yaml. Review each hit above and "
            "add the matching greenhouse_slug/lever_slug by hand if confirmed."
        )

    asyncio.run(_run())


# ── tailor ────────────────────────────────────────────────────────────────

@app.command()
def tailor(
    job_id: Optional[int] = typer.Option(None, "--job-id", help="Job ID from DB"),
    url: Optional[str] = typer.Option(None, "--url", help="URL to fetch job description"),
    base: Optional[str] = typer.Option(None, "--base", help="Override template: devops|nvidia|infosystems"),
    open_file: bool = typer.Option(False, "--open", help="Open generated .docx in LibreOffice"),
) -> None:
    """Analyse a job and generate a tailored CV .docx."""
    if job_id is None and url is None:
        typer.echo("Provide either --job-id or --url", err=True)
        raise typer.Exit(1)
    from agents.analyser_agent import run as analyser_run
    output_path = asyncio.run(analyser_run(job_id=job_id, url=url, base_template=base))
    if open_file:
        import subprocess
        try:
            subprocess.Popen(["xdg-open", str(output_path)])
        except FileNotFoundError:
            typer.echo("Warning: xdg-open not found — cannot open file automatically", err=True)
    typer.echo(f"Tailored CV saved: {output_path}")


# ── verify-linkedin ───────────────────────────────────────────────────────

@app.command(name="verify-linkedin")
def verify_linkedin() -> None:
    """Check each LinkedIn search URL returns results (does not call Apify — opens URLs only)."""
    import httpx
    from config.loader import get_linkedin_urls

    role_urls = get_linkedin_urls()
    typer.echo(f"Verifying {len(role_urls)} LinkedIn search URLs...\n")
    ok = 0
    fail = 0
    for role_cat, entry in role_urls.items():
        url = entry["url"]
        label = entry.get("label", role_cat)
        try:
            resp = httpx.get(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
                follow_redirects=True,
                timeout=10,
            )
            if resp.status_code == 200:
                typer.echo(f"  ✓ {label:35s} {resp.status_code}")
                ok += 1
            else:
                typer.echo(f"  ✗ {label:35s} HTTP {resp.status_code}")
                fail += 1
        except httpx.RequestError as e:
            typer.echo(f"  ✗ {label:35s} ERROR: {e}")
            fail += 1

    typer.echo(f"\nResults: {ok} reachable, {fail} failed")
    if fail:
        typer.echo("Open failed URLs in an incognito browser to inspect manually.")


# ── migrate-linkedin-urls ────────────────────────────────────────────────────

@app.command(name="migrate-linkedin-urls")
def migrate_linkedin_urls_cmd() -> None:
    """
    One-shot backfill: strip tracking query params from LinkedIn job_url rows
    written before _normalize_linkedin_url() applied at write time.

    Standalone command — does NOT run automatically on startup. Only touches
    source='linkedin' rows containing '?' in job_url; idempotent, safe to re-run.
    """
    from storage.db import migrate_linkedin_urls

    result = migrate_linkedin_urls()
    typer.echo(
        f"Scanned {result['scanned']} LinkedIn row(s) with tracking params: "
        f"{result['updated']} updated in place, {result['merged']} merged into "
        f"existing clean-URL rows (scores kept via max())."
    )
    if result["scanned"] == 0:
        typer.echo("Nothing to migrate.")


# ── telegram ──────────────────────────────────────────────────────────────

@app.command()
def telegram(
    test: bool = typer.Option(False, "--test"),
) -> None:
    """Test Telegram connectivity."""
    from notifications.router import send_test_ping
    ok = asyncio.run(send_test_ping())
    typer.echo("Telegram ping OK ✓" if ok else "Telegram ping FAILED ✗")


if __name__ == "__main__":
    app()
