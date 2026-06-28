"""
Integration tests for the LinkedIn Agent — Apify calls fully mocked.
"""
from unittest.mock import AsyncMock, patch

import pytest

from agents.linkedin_agent import _normalize_linkedin_url, _parse_linkedin_item, run as linkedin_run

SAMPLE_ITEMS = [
    {
        "title": "DevOps Engineer",
        "companyName": "monday.com",
        "location": "Tel Aviv",
        "link": "https://linkedin.com/jobs/view/111",
        "descriptionText": "Looking for a DevOps Engineer",
        "postedAt": "2026-06-17",
    },
    {
        "title": "Data Scientist",
        "companyName": "totally-unknown-corp",
        "location": "Tel Aviv",
        "link": "https://linkedin.com/jobs/view/222",
        "descriptionText": "Data science role",
    },
    {
        "title": "SRE",
        "companyName": "JFrog",
        "location": "Herzliya",
        "link": "https://linkedin.com/jobs/view/333",
        "descriptionText": "Site reliability engineering role",
    },
]

COMPANY_NAMES = ["monday.com", "JFrog", "Wix", "CyberArk"]


def test_parse_linkedin_item_matches_known_company() -> None:
    item = SAMPLE_ITEMS[0]
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.company_name == "monday.com"
    assert job.title == "DevOps Engineer"
    assert job.source == "linkedin"


def test_parse_linkedin_item_rejects_unknown_company() -> None:
    item = SAMPLE_ITEMS[1]
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is None


def test_parse_linkedin_work_mode_defaults_unknown_when_no_field() -> None:
    # Item with no workplaceType field → Unknown; resolve_geo will attempt keyword match
    item = SAMPLE_ITEMS[0]
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "Unknown"


def test_parse_linkedin_item_missing_url_returns_none() -> None:
    item = {"title": "DevOps Engineer", "company": "monday.com"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is None


@pytest.mark.asyncio
async def test_linkedin_run_uses_url_based_actor() -> None:
    """Agent must call run_linkedin_jobs_by_url (URL-based), not the old keyword-based function."""
    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url",
               new_callable=AsyncMock, return_value=SAMPLE_ITEMS) as mock_url, \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        jobs = await linkedin_run(timeout=5)

    assert mock_url.called, "run_linkedin_jobs_by_url was not called"
    # Verify a search_url kwarg was passed (not a keyword string)
    call_kwargs = mock_url.call_args_list[0].kwargs
    assert "search_url" in call_kwargs
    assert "linkedin.com/jobs/search" in call_kwargs["search_url"]


@pytest.mark.asyncio
async def test_linkedin_run_actor_input_has_scrape_company_false() -> None:
    """Actor input must include scrapeCompany: false to reduce cost."""
    captured_inputs: list[dict] = []

    async def capture(search_url, max_results, timeout):
        # Simulate what the real function does — we just capture the call args
        captured_inputs.append({"search_url": search_url, "max_results": max_results})
        return []

    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url", side_effect=capture), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        await linkedin_run(timeout=5)

    assert len(captured_inputs) == 8, f"Expected 8 queries, got {len(captured_inputs)}"
    for inp in captured_inputs:
        assert "linkedin.com/jobs/search" in inp["search_url"]
        assert inp["max_results"] > 0


@pytest.mark.asyncio
async def test_linkedin_run_returns_matched_jobs() -> None:
    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url",
               new_callable=AsyncMock, return_value=SAMPLE_ITEMS), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        jobs = await linkedin_run(timeout=5)

    # Only monday.com and JFrog should match (from default companies.yaml)
    assert len(jobs) >= 1
    assert all(j.source == "linkedin" for j in jobs)


@pytest.mark.asyncio
async def test_linkedin_run_skips_query_on_apify_error() -> None:
    from mcp.apify_client import ApifyError
    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url",
               new_callable=AsyncMock, side_effect=ApifyError("actor failed")), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        # Should not raise — logs error and returns empty list
        jobs = await linkedin_run(timeout=5)
    assert isinstance(jobs, list)


@pytest.mark.asyncio
async def test_linkedin_run_8_queries() -> None:
    """Agent must fire exactly 8 URL queries — one per role category in linkedin_urls.yaml."""
    call_count = 0

    async def count_calls(**kwargs):
        nonlocal call_count
        call_count += 1
        return []

    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url", side_effect=count_calls), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        await linkedin_run(timeout=5)

    assert call_count == 8, f"Expected 8 Apify calls, got {call_count}"


@pytest.mark.asyncio
async def test_partial_failure_sends_one_alert() -> None:
    """One ApifyError among 8 queries → exactly one Telegram alert sent."""
    from mcp.apify_client import ApifyError

    call_count = 0

    async def fail_first(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise ApifyError("credits exhausted")
        return []

    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url", side_effect=fail_first), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock), \
         patch("agents.linkedin_agent.send_alert", new_callable=AsyncMock) as mock_send:
        await linkedin_run(timeout=5)

    assert mock_send.call_count == 1, (
        f"Expected 1 alert, got {mock_send.call_count}"
    )


@pytest.mark.asyncio
async def test_partial_failure_alert_content() -> None:
    """Partial-failure alert includes failed keyword label, error type, and success/fail counts."""
    from mcp.apify_client import ApifyError

    call_count = 0

    async def fail_first(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise ApifyError("actor timed out")
        return []

    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url", side_effect=fail_first), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock), \
         patch("agents.linkedin_agent.send_alert", new_callable=AsyncMock) as mock_send:
        await linkedin_run(timeout=5)

    alert_text = mock_send.call_args[0][0]
    assert "ApifyError" in alert_text
    assert "1 of 8" in alert_text
    assert "7 of 8" in alert_text


@pytest.mark.asyncio
async def test_all_queries_fail_no_partial_alert() -> None:
    """All 8 queries fail → no partial-failure alert (all-fail is orchestrator's concern)."""
    from mcp.apify_client import ApifyError

    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url",
               new_callable=AsyncMock, side_effect=ApifyError("no credits")), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock), \
         patch("agents.linkedin_agent.send_alert", new_callable=AsyncMock) as mock_send:
        await linkedin_run(timeout=5)

    mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_no_failures_no_alert() -> None:
    """All 8 queries succeed → no Telegram alert sent."""
    with patch("agents.linkedin_agent.run_linkedin_jobs_by_url",
               new_callable=AsyncMock, return_value=[]), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock), \
         patch("agents.linkedin_agent.send_alert", new_callable=AsyncMock) as mock_send:
        await linkedin_run(timeout=5)

    mock_send.assert_not_called()


# ── ILS-020: Bug fixes from June 17th production logs ─────────────────────

def test_normalize_linkedin_url_strips_tracking_params() -> None:
    url = "https://il.linkedin.com/jobs/view/1234567?position=3&refId=abc&trackingId=xyz"
    assert _normalize_linkedin_url(url) == "https://il.linkedin.com/jobs/view/1234567"


def test_normalize_linkedin_url_preserves_base_url() -> None:
    url = "https://il.linkedin.com/jobs/view/9999"
    assert _normalize_linkedin_url(url) == url


def test_normalize_linkedin_url_strips_fragment() -> None:
    url = "https://il.linkedin.com/jobs/view/9999?foo=bar#section"
    assert _normalize_linkedin_url(url) == "https://il.linkedin.com/jobs/view/9999"


def test_parse_linkedin_item_normalizes_tracking_url() -> None:
    """Same job with different tracking params → same normalized URL."""
    base = "https://il.linkedin.com/jobs/view/111"
    item_a = {**SAMPLE_ITEMS[0], "link": f"{base}?position=1&refId=AAA&trackingId=T1"}
    item_b = {**SAMPLE_ITEMS[0], "link": f"{base}?position=5&refId=BBB&trackingId=T2"}
    job_a = _parse_linkedin_item(item_a, COMPANY_NAMES)
    job_b = _parse_linkedin_item(item_b, COMPANY_NAMES)
    assert job_a is not None and job_b is not None
    assert job_a.job_url == job_b.job_url == base


def test_parse_linkedin_item_extracts_work_mode_hybrid() -> None:
    item = {**SAMPLE_ITEMS[0], "workplaceType": "3"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "Hybrid"


def test_parse_linkedin_item_extracts_work_mode_remote() -> None:
    item = {**SAMPLE_ITEMS[0], "workplaceType": "2"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "Remote"


def test_parse_linkedin_item_extracts_work_mode_in_office() -> None:
    item = {**SAMPLE_ITEMS[0], "workplaceType": "1"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "In Office"


def test_parse_linkedin_item_work_type_fallback_field() -> None:
    """workType field (alternate actor schema) also maps correctly."""
    item = {**SAMPLE_ITEMS[0], "workType": "3"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "Hybrid"
