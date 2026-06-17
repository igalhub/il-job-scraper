"""
Integration tests for AllJobs, Drushim, and Comeet scrapers.
All HTTP calls are mocked — no live network requests made.
"""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from scrapers.alljobs import _parse_jobs as alljobs_parse
from scrapers.drushim import _parse_jobs as drushim_parse
from scrapers.comeet import _parse_jobs as comeet_parse, scrape as comeet_scrape, verify_slug

FIXTURES = Path(__file__).parent.parent / "fixtures"
BASE_TS = datetime(2026, 6, 17, 8, 0, 0, tzinfo=timezone.utc)


# ── AllJobs ─────────────────────────────────────────────────────────────────

def test_alljobs_parses_english_jobs() -> None:
    html = (FIXTURES / "sample_alljobs.html").read_text()
    jobs = alljobs_parse(html, BASE_TS)
    titles = [j.title for j in jobs]
    assert "DevOps Engineer" in titles
    assert "Site Reliability Engineer" in titles


def test_alljobs_skips_hebrew_titles() -> None:
    html = (FIXTURES / "sample_alljobs.html").read_text()
    jobs = alljobs_parse(html, BASE_TS)
    assert not any(j.title == "מהנדס תוכנה" for j in jobs)


def test_alljobs_source_is_alljobs() -> None:
    html = (FIXTURES / "sample_alljobs.html").read_text()
    jobs = alljobs_parse(html, BASE_TS)
    assert all(j.source == "alljobs" for j in jobs)


def test_alljobs_relative_date_resolved() -> None:
    html = (FIXTURES / "sample_alljobs.html").read_text()
    jobs = alljobs_parse(html, BASE_TS)
    devops_job = next(j for j in jobs if j.title == "DevOps Engineer")
    assert devops_job.posted_date == "2026-06-14T08:00:00Z"  # 3 days ago


def test_alljobs_today_resolved() -> None:
    html = (FIXTURES / "sample_alljobs.html").read_text()
    jobs = alljobs_parse(html, BASE_TS)
    sre_job = next(j for j in jobs if j.title == "Site Reliability Engineer")
    assert sre_job.posted_date == "2026-06-17T08:00:00Z"  # today


# ── Drushim ─────────────────────────────────────────────────────────────────

def test_drushim_parses_english_jobs() -> None:
    html = (FIXTURES / "sample_drushim.html").read_text()
    jobs = drushim_parse(html, BASE_TS)
    titles = [j.title for j in jobs]
    assert "Platform Engineer" in titles
    assert "Cloud Support Engineer" in titles


def test_drushim_skips_hebrew_titles() -> None:
    html = (FIXTURES / "sample_drushim.html").read_text()
    jobs = drushim_parse(html, BASE_TS)
    assert not any(j.title == "כתב מטעם" for j in jobs)


def test_drushim_source_is_drushim() -> None:
    html = (FIXTURES / "sample_drushim.html").read_text()
    jobs = drushim_parse(html, BASE_TS)
    assert all(j.source == "drushim" for j in jobs)


def test_drushim_week_ago_resolved() -> None:
    html = (FIXTURES / "sample_drushim.html").read_text()
    jobs = drushim_parse(html, BASE_TS)
    platform_job = next(j for j in jobs if j.title == "Platform Engineer")
    assert platform_job.posted_date == "2026-06-10T08:00:00Z"


# ── Comeet ─────────────────────────────────────────────────────────────────

def test_comeet_parses_english_jobs() -> None:
    html = (FIXTURES / "sample_comeet.html").read_text()
    jobs = comeet_parse(html, "AppsFlyer", "https://www.comeet.com/jobs/appsflyer", BASE_TS)
    titles = [j.title for j in jobs]
    assert "DevOps Engineer" in titles
    assert "Site Reliability Engineer" in titles


def test_comeet_skips_hebrew_titles() -> None:
    html = (FIXTURES / "sample_comeet.html").read_text()
    jobs = comeet_parse(html, "AppsFlyer", "https://www.comeet.com/jobs/appsflyer", BASE_TS)
    assert not any(j.title == "מהנדס פיתוח" for j in jobs)


def test_comeet_source_is_comeet() -> None:
    html = (FIXTURES / "sample_comeet.html").read_text()
    jobs = comeet_parse(html, "AppsFlyer", "https://www.comeet.com/jobs/appsflyer", BASE_TS)
    assert all(j.source == "comeet" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_comeet_scrape_returns_empty_on_404() -> None:
    respx.get("https://www.comeet.com/jobs/badslug").mock(
        return_value=httpx.Response(404, text="Not Found")
    )
    result = await comeet_scrape("Fake Corp", "badslug", timeout=5)
    assert result == []


@pytest.mark.asyncio
@respx.mock
async def test_comeet_scrape_returns_empty_on_connection_error() -> None:
    respx.get("https://www.comeet.com/jobs/brokenslug").mock(
        side_effect=httpx.ConnectError("refused")
    )
    result = await comeet_scrape("Broken Corp", "brokenslug", timeout=5)
    assert result == []


@pytest.mark.asyncio
@respx.mock
async def test_comeet_scrape_parses_html_on_200() -> None:
    html = (FIXTURES / "sample_comeet.html").read_text()
    respx.get("https://www.comeet.com/jobs/appsflyer").mock(
        return_value=httpx.Response(200, text=html)
    )
    jobs = await comeet_scrape("AppsFlyer", "appsflyer", timeout=5)
    assert len(jobs) >= 1
    assert any(j.title == "DevOps Engineer" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_verify_slug_true_on_200() -> None:
    respx.get("https://www.comeet.com/jobs/appsflyer").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )
    assert await verify_slug("appsflyer", timeout=5) is True


@pytest.mark.asyncio
@respx.mock
async def test_verify_slug_false_on_404() -> None:
    respx.get("https://www.comeet.com/jobs/badslug").mock(
        return_value=httpx.Response(404)
    )
    assert await verify_slug("badslug", timeout=5) is False


# ── AllJobs scrape() httpx fallback path ───────────────────────────────────

@pytest.mark.asyncio
async def test_alljobs_scrape_uses_playwright_fallback_when_httpx_empty() -> None:
    """When httpx returns empty, scrape() must call scrape_with_playwright."""
    html = (FIXTURES / "sample_alljobs.html").read_text()

    with patch("scrapers.alljobs._fetch_html", new_callable=AsyncMock, return_value="") as mock_fetch, \
         patch("scrapers.alljobs.scrape_with_playwright", new_callable=AsyncMock, return_value=html) as mock_pw, \
         patch("scrapers.alljobs.asyncio.sleep", new_callable=AsyncMock):
        from scrapers.alljobs import scrape
        jobs = await scrape(["DevOps Engineer"], timeout=5)

    mock_fetch.assert_called_once()
    mock_pw.assert_called_once()
    assert any(j.title == "DevOps Engineer" for j in jobs)
