"""
Integration tests for the LinkedIn Agent — Apify calls fully mocked.
"""
from unittest.mock import AsyncMock, patch

import pytest

from agents.linkedin_agent import _parse_linkedin_item, run as linkedin_run

SAMPLE_ITEMS = [
    {
        "title": "DevOps Engineer",
        "company": "monday.com",
        "location": "Tel Aviv",
        "jobUrl": "https://linkedin.com/jobs/view/111",
        "workType": "3",
        "description": "Looking for a DevOps Engineer",
    },
    {
        "title": "Data Scientist",
        "company": "totally-unknown-corp",
        "location": "Tel Aviv",
        "jobUrl": "https://linkedin.com/jobs/view/222",
        "description": "Data science role",
    },
    {
        "title": "SRE",
        "company": "JFrog",
        "location": "Herzliya",
        "jobUrl": "https://linkedin.com/jobs/view/333",
        "workType": "1",
        "description": "Site reliability engineering role",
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


def test_parse_linkedin_work_mode_hybrid() -> None:
    item = SAMPLE_ITEMS[0]  # workType=3
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "Hybrid"


def test_parse_linkedin_work_mode_in_office() -> None:
    item = SAMPLE_ITEMS[2]  # workType=1
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is not None
    assert job.work_mode == "In Office"


def test_parse_linkedin_item_missing_url_returns_none() -> None:
    item = {"title": "DevOps Engineer", "company": "monday.com"}
    job = _parse_linkedin_item(item, COMPANY_NAMES)
    assert job is None


@pytest.mark.asyncio
async def test_linkedin_run_returns_matched_jobs() -> None:
    with patch("agents.linkedin_agent.run_linkedin_jobs",
               new_callable=AsyncMock, return_value=SAMPLE_ITEMS), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        jobs = await linkedin_run(timeout=5)

    # Only monday.com and JFrog should match (from default companies.yaml)
    assert len(jobs) >= 1
    assert all(j.source == "linkedin" for j in jobs)


@pytest.mark.asyncio
async def test_linkedin_run_skips_query_on_apify_error() -> None:
    from mcp.apify_client import ApifyError
    with patch("agents.linkedin_agent.run_linkedin_jobs",
               new_callable=AsyncMock, side_effect=ApifyError("actor failed")), \
         patch("agents.linkedin_agent.asyncio.sleep", new_callable=AsyncMock):
        # Should not raise — logs error and returns empty
        jobs = await linkedin_run(timeout=5)
    assert isinstance(jobs, list)
