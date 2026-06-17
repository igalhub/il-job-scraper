import pytest
import respx
import httpx

from mcp.apify_client import run_linkedin_jobs, ApifyError, validate_token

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
