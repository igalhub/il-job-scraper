import asyncio
import typer
from dotenv import load_dotenv

load_dotenv()

from logging_config import setup_logging

setup_logging()

app = typer.Typer(help="IL Job Scraper — automated Israeli Hi-Tech job intelligence")


@app.command()
def init(
    skip_playwright: bool = typer.Option(False, "--skip-playwright", help="Skip Playwright check"),
) -> None:
    """Initialise DB and run all startup checks."""
    from startup_check import check_and_exit
    check_and_exit(skip_playwright=skip_playwright)


@app.command(name="verify-comeet")
def verify_comeet() -> None:
    """Validate all Comeet slugs from companies.yaml against live URLs."""
    from config.loader import load_companies
    from scrapers.comeet import verify_all_slugs

    companies = load_companies()
    comeet_companies = [c for c in companies if c.get("comeet_slug")]
    print(f"Verifying {len(comeet_companies)} Comeet slugs...\n")
    results = asyncio.run(verify_all_slugs(companies))
    ok = sum(1 for v in results.values() if v)
    fail = len(results) - ok
    print(f"\nResults: {ok} OK, {fail} FAILED")
    if fail > 0:
        print("Failed companies fall back to LinkedIn/AllJobs sources automatically.")


if __name__ == "__main__":
    app()
