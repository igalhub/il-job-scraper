import json

import pytest
import respx
import httpx

from mcp.apify_client import run_linkedin_jobs, run_linkedin_jobs_by_url, ApifyError, validate_token

ACTOR_URL = "https://api.apify.com/v2/acts/curious_coder~linkedin-jobs-scraper/run-sync-get-dataset-items"


@pytest.mark.asyncio
@respx.mock
async def test_returns_list_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    respx.post(ACTOR_URL).mock(
        return_value=httpx.Response(200, json=[
            {"title": "DevOps Engineer", "company": "monday.com", "location": "Tel Aviv"},
        ])
    )
    results = await run_linkedin_jobs("DevOps Engineer", max_results=25)
    assert len(results) == 1
    assert results[0]["title"] == "DevOps Engineer"


@pytest.mark.asyncio
async def test_raises_apify_error_when_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    with pytest.raises(ApifyError, match="APIFY_TOKEN"):
        await run_linkedin_jobs("DevOps Engineer")


@pytest.mark.asyncio
@respx.mock
async def test_raises_apify_error_on_second_http_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    respx.post(ACTOR_URL).mock(return_value=httpx.Response(500, text="Internal Server Error"))
    with pytest.raises(ApifyError, match="HTTP 500"):
        # timeout set to 0 so retry sleep is effectively skipped in test
        await run_linkedin_jobs("DevOps Engineer", timeout=5)


@pytest.mark.asyncio
@respx.mock
async def test_raises_apify_error_on_second_request_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    respx.post(ACTOR_URL).mock(side_effect=httpx.ConnectError("connection refused"))
    with pytest.raises(ApifyError, match="Request error"):
        await run_linkedin_jobs("SRE", timeout=5)


@pytest.mark.asyncio
@respx.mock
async def test_run_by_url_sends_urls_plain_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_linkedin_jobs_by_url must send urls as plain strings, not objects."""
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    captured_body: list[dict] = []

    def capture(request: httpx.Request) -> httpx.Response:
        captured_body.append(json.loads(request.content))
        return httpx.Response(200, json=[{"title": "SRE", "link": "https://linkedin.com/jobs/1"}])

    respx.post(ACTOR_URL).mock(side_effect=capture)
    results = await run_linkedin_jobs_by_url(
        "https://linkedin.com/jobs/search?keywords=DevOps", max_results=10
    )
    assert len(results) == 1
    body = captured_body[0]
    assert "urls" in body, "Actor input must use 'urls' key"
    assert isinstance(body["urls"][0], str), "urls items must be plain strings, not objects"
    assert "searchUrls" not in body, "Old 'searchUrls' key must not be sent"
    assert "scrapeCompany" not in body, "Unsupported 'scrapeCompany' field must not be sent"
    assert body.get("maxJobs") == 10


@pytest.mark.asyncio
async def test_run_by_url_raises_when_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    with pytest.raises(ApifyError, match="APIFY_TOKEN"):
        await run_linkedin_jobs_by_url("https://linkedin.com/jobs/search?keywords=SRE")


@pytest.mark.asyncio
@respx.mock
async def test_validate_token_true_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get("https://api.apify.com/v2/users/me").mock(
        return_value=httpx.Response(200, json={"data": {"username": "igalhub"}})
    )
    assert await validate_token("test-token") is True


@pytest.mark.asyncio
@respx.mock
async def test_validate_token_false_on_401(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get("https://api.apify.com/v2/users/me").mock(
        return_value=httpx.Response(401, text="Unauthorized")
    )
    assert await validate_token("bad-token") is False


@pytest.mark.asyncio
@respx.mock
async def test_validate_token_false_on_request_error(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get("https://api.apify.com/v2/users/me").mock(
        side_effect=httpx.ConnectError("no connection")
    )
    assert await validate_token("any-token") is False


@pytest.mark.asyncio
@respx.mock
async def test_run_linkedin_jobs_retries_exactly_once_then_skips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """docs/SPEC.md: Apify Actor error → retry once after 30s → skip query. Confirm
    exactly one retry (not zero, not more) and a clean ApifyError, not a crash, once
    the retry is also exhausted."""
    monkeypatch.setenv("APIFY_TOKEN", "test-token")

    sleep_calls: list = []

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("mcp.apify_client.asyncio.sleep", fake_sleep)

    call_count = {"n": 0}

    def responder(request):
        call_count["n"] += 1
        return httpx.Response(500, text="Internal Server Error")

    respx.post(ACTOR_URL).mock(side_effect=responder)

    with pytest.raises(ApifyError, match="HTTP 500"):
        await run_linkedin_jobs("DevOps Engineer", timeout=5)

    assert call_count["n"] == 2  # initial attempt + exactly one retry, not more
    assert sleep_calls == [30]  # exactly one 30s backoff sleep between them
