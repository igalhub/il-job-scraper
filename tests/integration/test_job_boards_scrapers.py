"""
Integration tests for AllJobs, Drushim, Greenhouse, and Lever scrapers.
All HTTP calls are mocked — no live network requests made.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from scrapers.alljobs import _parse_jobs as alljobs_parse
from scrapers.drushim import _parse_jobs as drushim_parse
from scrapers.greenhouse import scrape as greenhouse_scrape, verify_slug as gh_verify
from scrapers.lever import scrape as lever_scrape, verify_slug as lever_verify

FIXTURES = Path(__file__).parent.parent / "fixtures"
BASE_TS = datetime(2026, 6, 17, 8, 0, 0, tzinfo=timezone.utc)

GH_API = "https://boards-api.greenhouse.io/v1/boards/wiz/jobs"
GH_BAD_API = "https://boards-api.greenhouse.io/v1/boards/badslug/jobs"
LEVER_API = "https://api.lever.co/v0/postings/appsflyer?mode=json"
LEVER_BAD_API = "https://api.lever.co/v0/postings/badslug?mode=json"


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


# ── Greenhouse ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_extracts_israel_jobs() -> None:
    """Greenhouse JSON → jobs with Israel location extracted; non-Israel discarded."""
    data = json.loads((FIXTURES / "sample_greenhouse_response.json").read_text())
    respx.get(GH_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await greenhouse_scrape("Wiz", "wiz", timeout=5)
    titles = [j.title for j in jobs]
    assert "DevOps Engineer" in titles
    # New York job should be filtered out
    assert not any("New York" in j.location_raw for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_filters_non_role_keywords() -> None:
    """Jobs not matching any role keyword are discarded."""
    data = json.loads((FIXTURES / "sample_greenhouse_response.json").read_text())
    respx.get(GH_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await greenhouse_scrape("Wiz", "wiz", timeout=5)
    # "Data Scientist" is in the fixture but not a target role keyword
    assert not any(j.title == "Data Scientist" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_source_is_greenhouse() -> None:
    data = json.loads((FIXTURES / "sample_greenhouse_response.json").read_text())
    respx.get(GH_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await greenhouse_scrape("Wiz", "wiz", timeout=5)
    assert all(j.source == "greenhouse" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_invalid_slug_returns_empty() -> None:
    """404 for unknown slug → empty list, no exception."""
    respx.get(GH_BAD_API).mock(return_value=httpx.Response(404, text="Not Found"))
    jobs = await greenhouse_scrape("Fake Corp", "badslug", timeout=5)
    assert jobs == []


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_connection_error_returns_empty() -> None:
    respx.get(GH_API).mock(side_effect=httpx.ConnectError("refused"))
    jobs = await greenhouse_scrape("Wiz", "wiz", timeout=5)
    assert jobs == []


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_verify_slug_true_on_200() -> None:
    respx.get(GH_API).mock(return_value=httpx.Response(200, json={"jobs": []}))
    assert await gh_verify("wiz", timeout=5) is True


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_verify_slug_false_on_404() -> None:
    respx.get(GH_BAD_API).mock(return_value=httpx.Response(404))
    assert await gh_verify("badslug", timeout=5) is False


# ── Lever ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_lever_extracts_israel_jobs() -> None:
    """Lever JSON → jobs with Israel location extracted; non-Israel discarded."""
    data = json.loads((FIXTURES / "sample_lever_response.json").read_text())
    respx.get(LEVER_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await lever_scrape("AppsFlyer", "appsflyer", timeout=5)
    titles = [j.title for j in jobs]
    assert "Junior DevOps Engineer" in titles
    assert "IT Operations Engineer" in titles
    # London job should be filtered out
    assert not any("London" in j.location_raw for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_lever_filters_non_role_keywords() -> None:
    """Jobs not matching any role keyword are discarded."""
    data = json.loads((FIXTURES / "sample_lever_response.json").read_text())
    respx.get(LEVER_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await lever_scrape("AppsFlyer", "appsflyer", timeout=5)
    assert not any(j.title == "Product Designer" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_lever_source_is_lever() -> None:
    data = json.loads((FIXTURES / "sample_lever_response.json").read_text())
    respx.get(LEVER_API).mock(return_value=httpx.Response(200, json=data))
    jobs = await lever_scrape("AppsFlyer", "appsflyer", timeout=5)
    assert all(j.source == "lever" for j in jobs)


@pytest.mark.asyncio
@respx.mock
async def test_lever_invalid_slug_returns_empty() -> None:
    """404 for unknown slug → empty list, no exception."""
    respx.get(LEVER_BAD_API).mock(return_value=httpx.Response(404, text="Not Found"))
    jobs = await lever_scrape("Fake Corp", "badslug", timeout=5)
    assert jobs == []


@pytest.mark.asyncio
@respx.mock
async def test_lever_connection_error_returns_empty() -> None:
    respx.get(LEVER_API).mock(side_effect=httpx.ConnectError("refused"))
    jobs = await lever_scrape("AppsFlyer", "appsflyer", timeout=5)
    assert jobs == []


@pytest.mark.asyncio
@respx.mock
async def test_lever_verify_slug_true_on_200() -> None:
    respx.get(LEVER_API).mock(return_value=httpx.Response(200, json=[]))
    assert await lever_verify("appsflyer", timeout=5) is True


@pytest.mark.asyncio
@respx.mock
async def test_lever_verify_slug_false_on_404() -> None:
    respx.get(LEVER_BAD_API).mock(return_value=httpx.Response(404))
    assert await lever_verify("badslug", timeout=5) is False


# ── AllJobs scrape() httpx fallback path ─────────────────────────────────────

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
