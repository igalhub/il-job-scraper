"""
Integration tests for scrapers/ats_probe.py's authenticity checks.
All HTTP calls are mocked — no live network requests made.
"""
import httpx
import pytest
import respx

from scrapers.ats_probe import (
    FAKE_SLUG,
    probe_ashby,
    probe_greenhouse,
    probe_lever,
    sanity_check_fake_slug_rejected,
)

GH_URL = "https://boards-api.greenhouse.io/v1/boards/payoneer/jobs"
LEVER_URL = "https://api.lever.co/v0/postings/cloudinary?mode=json"
LEVER_PAGE_URL = "https://jobs.lever.co/cloudinary"
ASHBY_URL = "https://api.ashbyhq.com/posting-api/job-board/snyk"
ASHBY_PAGE_URL = "https://jobs.ashbyhq.com/snyk"


# ── Greenhouse ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_confirms_via_company_name_field() -> None:
    respx.get(GH_URL).mock(return_value=httpx.Response(
        200, json={"jobs": [{"title": "Backend Engineer", "company_name": "Payoneer"}]},
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_greenhouse(client, "Payoneer", "payoneer")
    assert hit is not None
    assert hit.confidence == "confirmed"


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_rejects_mismatched_company_name() -> None:
    """A 200 response for a slug that resolves to an unrelated company must NOT be trusted —
    this is the core false-positive-risk case ADR-001 explicitly flags."""
    respx.get(GH_URL).mock(return_value=httpx.Response(
        200, json={"jobs": [{"title": "Engineer", "company_name": "SomeUnrelatedCorp"}]},
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_greenhouse(client, "Payoneer", "payoneer")
    assert hit is None


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_404_returns_none() -> None:
    respx.get(GH_URL).mock(return_value=httpx.Response(404))
    async with httpx.AsyncClient() as client:
        hit = await probe_greenhouse(client, "Payoneer", "payoneer")
    assert hit is None


@pytest.mark.asyncio
@respx.mock
async def test_greenhouse_empty_board_reported_unverified_not_confirmed() -> None:
    """A real board with 0 current postings (Wiz/Snyk's actual case on Ashby) has no
    company_name field to check — must be reported, but only as unverified, not confirmed."""
    respx.get(GH_URL).mock(return_value=httpx.Response(200, json={"jobs": []}))
    async with httpx.AsyncClient() as client:
        hit = await probe_greenhouse(client, "Payoneer", "payoneer")
    assert hit is not None
    assert hit.confidence == "unverified"


# ── Lever ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_lever_confirms_via_hosted_page_title() -> None:
    respx.get(LEVER_URL).mock(return_value=httpx.Response(
        200, json=[{"text": "Staff Engineer", "hostedUrl": "https://jobs.lever.co/cloudinary/x"}],
    ))
    respx.get(LEVER_PAGE_URL).mock(return_value=httpx.Response(
        200, text="<html><head><title>Cloudinary</title></head></html>",
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_lever(client, "Cloudinary", "cloudinary")
    assert hit is not None
    assert hit.confidence == "confirmed"


@pytest.mark.asyncio
@respx.mock
async def test_lever_rejects_mismatched_page_title() -> None:
    respx.get(LEVER_URL).mock(return_value=httpx.Response(
        200, json=[{"text": "Staff Engineer", "hostedUrl": "https://jobs.lever.co/cloudinary/x"}],
    ))
    respx.get(LEVER_PAGE_URL).mock(return_value=httpx.Response(
        200, text="<html><head><title>SomeUnrelatedCorp</title></head></html>",
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_lever(client, "Cloudinary", "cloudinary")
    assert hit is not None
    assert hit.confidence == "unverified"


@pytest.mark.asyncio
@respx.mock
async def test_lever_404_returns_none() -> None:
    respx.get(LEVER_URL).mock(return_value=httpx.Response(404))
    async with httpx.AsyncClient() as client:
        hit = await probe_lever(client, "Cloudinary", "cloudinary")
    assert hit is None


@pytest.mark.asyncio
@respx.mock
async def test_lever_empty_postings_returns_none() -> None:
    respx.get(LEVER_URL).mock(return_value=httpx.Response(200, json=[]))
    async with httpx.AsyncClient() as client:
        hit = await probe_lever(client, "Cloudinary", "cloudinary")
    assert hit is None


# ── Ashby ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_ashby_confirms_via_hosted_page_title() -> None:
    respx.get(ASHBY_URL).mock(return_value=httpx.Response(200, json={"jobs": []}))
    respx.get(ASHBY_PAGE_URL).mock(return_value=httpx.Response(
        200, text="<html><head><title>Snyk Jobs</title></head></html>",
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_ashby(client, "Snyk", "snyk")
    assert hit is not None
    assert hit.confidence == "confirmed"


@pytest.mark.asyncio
@respx.mock
async def test_ashby_rejects_generic_fallback_title() -> None:
    """Ashby's hosted page returns 200 with a generic "Jobs" title shell for ANY slug, real or
    fake — this must not be mistaken for a real, confirmed board."""
    respx.get(ASHBY_URL).mock(return_value=httpx.Response(200, json={"jobs": []}))
    respx.get(ASHBY_PAGE_URL).mock(return_value=httpx.Response(
        200, text="<html><head><title>Jobs</title></head></html>",
    ))
    async with httpx.AsyncClient() as client:
        hit = await probe_ashby(client, "Snyk", "snyk")
    assert hit is not None
    assert hit.confidence == "unverified"


@pytest.mark.asyncio
@respx.mock
async def test_ashby_api_404_returns_none() -> None:
    respx.get(ASHBY_URL).mock(return_value=httpx.Response(404))
    async with httpx.AsyncClient() as client:
        hit = await probe_ashby(client, "Snyk", "snyk")
    assert hit is None


# ── Fake-slug sanity check ──────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_sanity_check_passes_when_all_platforms_404_fake_slug() -> None:
    respx.get(f"https://boards-api.greenhouse.io/v1/boards/{FAKE_SLUG}/jobs").mock(
        return_value=httpx.Response(404))
    respx.get(f"https://api.lever.co/v0/postings/{FAKE_SLUG}?mode=json").mock(
        return_value=httpx.Response(404))
    respx.get(f"https://api.ashbyhq.com/posting-api/job-board/{FAKE_SLUG}").mock(
        return_value=httpx.Response(404))
    results = await sanity_check_fake_slug_rejected()
    assert all(results.values())


@pytest.mark.asyncio
@respx.mock
async def test_sanity_check_flags_platform_that_returns_200_for_fake_slug() -> None:
    """If a platform ever stops 404ing on a nonexistent slug, the sanity check must catch it —
    this is the guard against silently trusting a false-positive existence signal."""
    respx.get(f"https://boards-api.greenhouse.io/v1/boards/{FAKE_SLUG}/jobs").mock(
        return_value=httpx.Response(200, json={"jobs": []}))
    respx.get(f"https://api.lever.co/v0/postings/{FAKE_SLUG}?mode=json").mock(
        return_value=httpx.Response(404))
    respx.get(f"https://api.ashbyhq.com/posting-api/job-board/{FAKE_SLUG}").mock(
        return_value=httpx.Response(404))
    results = await sanity_check_fake_slug_rejected()
    assert results["greenhouse"] is False
    assert results["lever"] is True
    assert results["ashby"] is True
