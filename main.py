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


if __name__ == "__main__":
    app()
