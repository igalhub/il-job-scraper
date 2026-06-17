from datetime import datetime, timezone
from pathlib import Path

from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from storage.db import DB_PATH
from storage.exporter import get_jobs_for_dashboard, get_run_stats, get_status_counts

console = Console()

WORK_MODE_ICONS = {"In Office": "🏢", "Hybrid": "🔀", "Remote": "🏠", "Unknown": "📍"}

STAR_LABELS = [
    (0.9, "★★★★★"),
    (0.7, "★★★★☆"),
    (0.5, "★★★☆☆"),
    (0.3, "★★☆☆☆"),
    (0.0, "★☆☆☆☆"),
]


def _stars(score: float) -> str:
    for threshold, label in STAR_LABELS:
        if score >= threshold:
            return label
    return "★☆☆☆☆"


def _score_color(score: float) -> str:
    if score >= 0.9:
        return "bright_green"
    if score >= 0.7:
        return "green"
    if score >= 0.5:
        return "yellow"
    return "dim"


def show(
    work_mode: str | None = None,
    region: str | None = None,
    role: str | None = None,
    source: str | None = None,
    score_min: float = 0.0,
    db_path: Path = DB_PATH,
) -> None:
    jobs = get_jobs_for_dashboard(
        work_mode=work_mode,
        region=region,
        role=role,
        source=source,
        score_min=score_min,
        db_path=db_path,
    )
    status_counts = get_status_counts(db_path)
    stats = get_run_stats(period_days=30, db_path=db_path)

    now_str = datetime.now(timezone.utc).strftime("%a %d %b %H:%M")

    # ── Header ────────────────────────────────────────────────────────────
    console.print(
        Panel(
            f"[bold cyan]IL Job Scraper[/] — Last checked: [dim]{now_str}[/]  🇮🇱",
            border_style="blue",
        )
    )

    # ── Stats row ────────────────────────────────────────────────────────
    new_count = sum(1 for j in jobs if j.get("is_new"))
    stats_text = (
        f"[bold]{len(jobs)}[/] jobs shown  |  "
        f"[bright_green]{new_count} new[/]  |  "
        f"Applied: {status_counts.get('applied', 0)}  "
        f"Interviewing: {status_counts.get('interviewing', 0)}  "
        f"Offers: {status_counts.get('offer', 0)}  "
        f"Rejected: {status_counts.get('rejected', 0)}"
    )
    console.print(Panel(stats_text, border_style="dim"))

    # ── Job table ────────────────────────────────────────────────────────
    table = Table(show_header=True, header_style="bold magenta", border_style="dim", expand=True)
    table.add_column("Score", width=10)
    table.add_column("Company", style="cyan", min_width=14)
    table.add_column("Title", min_width=22)
    table.add_column("Mode", width=4)
    table.add_column("Location", min_width=12)
    table.add_column("Source", width=12, style="dim")
    table.add_column("Status", width=10)

    for job in jobs:
        score = job.get("rank_score") or job.get("relevance_score") or 0.0
        stars = Text(_stars(score), style=_score_color(score))
        mode_icon = WORK_MODE_ICONS.get(job.get("work_mode", ""), "📍")
        location = job.get("city") or "–"
        is_new = job.get("is_new", 0)
        title = ("🆕 " if is_new else "") + (job.get("title") or "")
        status = job.get("status") or "new"

        table.add_row(
            stars,
            job.get("company") or "–",
            title,
            mode_icon,
            location,
            (job.get("source") or "").replace("_", " "),
            status,
        )

    console.print(table)

    # ── Footer hints ─────────────────────────────────────────────────────
    console.print(
        "[dim]🏢 In Office  🔀 Hybrid  🏠 Remote  |  "
        "Filter: --work-mode --region --role --source --score-min[/]"
    )
