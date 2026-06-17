"""
Integration tests for the Careers Agent.
All HTTP and Playwright calls are mocked.
"""
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from agents.careers_agent import run as careers_run
from storage.models import JobPosting

SAMPLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>monday.com Careers</title>
  <meta name="description" content="Join the monday.com team">
</head>
<body>
  <header><h1>Open Positions at monday.com</h1></header>
  <main>
    <section class="positions">
      <div class="job-card">
        <h2>DevOps Engineer</h2>
        <span class="location">Tel Aviv, Israel</span>
        <a href="https://monday.com/jobs/devops-1">Apply Now</a>
      </div>
      <div class="job-card">
        <h2>Platform Engineer</h2>
        <span class="location">Herzliya, Israel</span>
        <a href="https://monday.com/jobs/platform-2">Apply Now</a>
      </div>
      <div class="job-card">
        <h2>Site Reliability Engineer</h2>
        <span class="location">Tel Aviv, Israel</span>
        <a href="https://monday.com/jobs/sre-3">Apply Now</a>
      </div>
    </section>
  </main>
  <footer><p>monday.com Ltd. All rights reserved.</p></footer>
</body>
</html>"""

COMPANIES = [
    {"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"},
    {"name": "Check Point", "careers_url": "https://checkpoint.com/careers", "scraper": "linkedin_only"},
]


@pytest.mark.asyncio
async def test_linkedin_only_company_skipped() -> None:
    """Companies with scraper='linkedin_only' must not be scraped by careers agent."""
    called = []

    async def mock_playwright(url, **kwargs):
        called.append(url)
        return ""

    with patch("agents.careers_agent.scrape_with_playwright", side_effect=mock_playwright):
        await careers_run(COMPANIES, timeout=5)

    assert not any("checkpoint" in u.lower() for u in called), \
        "linkedin_only company was scraped"


@pytest.mark.asyncio
async def test_playwright_success_returns_jobs() -> None:
    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=SAMPLE_HTML) as mock_pw, \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    mock_pw.assert_called_once()
    assert len(jobs) >= 1


@pytest.mark.asyncio
@respx.mock
async def test_httpx_fallback_called_when_playwright_empty() -> None:
    respx.get("https://monday.com/careers").mock(
        return_value=httpx.Response(200, text=SAMPLE_HTML)
    )
    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert len(jobs) >= 1


@pytest.mark.asyncio
@respx.mock
async def test_firecrawl_called_when_both_fail_and_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.get("https://monday.com/careers").mock(return_value=httpx.Response(403, text="Forbidden"))

    firecrawl_called = []

    async def mock_firecrawl(url, **kwargs):
        firecrawl_called.append(url)
        return "# Jobs\n[DevOps Engineer](https://monday.com/jobs/devops-fc)"

    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("mcp.firecrawl.scrape_url", side_effect=mock_firecrawl), \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert len(firecrawl_called) == 1


@pytest.mark.asyncio
@respx.mock
async def test_both_fail_logs_and_continues(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    respx.get("https://monday.com/careers").mock(return_value=httpx.Response(503, text="error"))

    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("agents.careers_agent.increment_company_failures", return_value=1):
        # Should not raise — returns empty list
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert isinstance(jobs, list)
