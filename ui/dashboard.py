from datetime import datetime, timezone
from pathlib import Path

from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from storage.db import DB_PATH
from storage.exporter import (
    get_jobs_for_dashboard,
    get_last_run_cost,
    get_last_run_sources,
    get_recent_runs,
    get_run_stats,
    get_status_counts,
)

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

    # ── Last run: sources + cost ─────────────────────────────────────────
    sources = get_last_run_sources(db_path)
    if sources:
        src_parts = [
            f"{src.replace('_', ' ')}: {cnt}"
            for src, cnt in sorted(sources.items(), key=lambda x: -x[1])
            if cnt > 0
        ]
        sources_line = "  |  ".join(src_parts)
    else:
        sources_line = "[dim]no data[/]"

    cost = get_last_run_cost(db_path)
    if cost:
        cost_line = (
            f"Apify: ${cost.get('apify', 0):.3f}  |  "
            f"Claude: ${cost.get('claude', 0):.3f}  |  "
            f"Total: ${cost.get('total', 0):.3f}"
        )
    else:
        cost_line = "[dim]no data[/]"

    console.print(
        Panel(
            f"[bold]Sources:[/]  {sources_line}\n[bold]Cost:[/]     {cost_line}",
            title="[bold]Last run[/]",
            border_style="dim",
        )
    )

    # ── Run trend ────────────────────────────────────────────────────────
    recent_runs = get_recent_runs(db_path=db_path)
    trend_table = Table(show_header=True, header_style="bold", border_style="dim", box=None, expand=True)
    trend_table.add_column("Date", style="dim", min_width=17)
    trend_table.add_column("Found", justify="right", width=6)
    trend_table.add_column("New", justify="right", width=6)
    trend_table.add_column("Errors", justify="right", width=7)
    trend_table.add_column("Status", width=10)

    if recent_runs:
        for r in recent_runs:
            try:
                date_str = datetime.fromisoformat(r["started_at"]).strftime("%Y-%m-%d %H:%M")
            except (ValueError, TypeError):
                date_str = (r.get("started_at") or "")[:16]
            status = r.get("status", "")
            status_text = Text("✓ success" if status == "success" else "✗ failed",
                               style="green" if status == "success" else "red")
            trend_table.add_row(
                date_str,
                str(r.get("jobs_found") or 0),
                str(r.get("jobs_new") or 0),
                str(r.get("errors") or 0),
                status_text,
            )
    else:
        trend_table.add_row("[dim]no runs yet[/]", "", "", "", "")

    console.print(Panel(trend_table, title="[bold]Run trend (last 5)[/]", border_style="dim"))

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
