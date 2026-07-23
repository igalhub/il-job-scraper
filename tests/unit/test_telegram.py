import json

import pytest
import respx
import httpx
from pathlib import Path
from unittest.mock import AsyncMock

from notifications.telegram import (
    send_instant_alert,
    send_digest,
    send_message,
    send_tailor_complete,
    send_test_ping,
)
from storage.models import JobPosting, RunSummary


def make_job(**kwargs) -> JobPosting:
    defaults = dict(
        company_name="monday.com",
        title="DevOps Engineer",
        job_url="https://monday.com/jobs/1",
        source="linkedin",
        city="Tel Aviv",
        region="central",
        work_mode="Hybrid",
        relevance_score=0.85,
    )
    defaults.update(kwargs)
    return JobPosting(**defaults)


def make_summary(**kwargs) -> RunSummary:
    defaults = dict(
        started_at="2026-06-17T08:00:00Z",
        completed_at="2026-06-17T08:04:00Z",
        jobs_found=50,
        jobs_new=10,
        errors=0,
        status="success",
        sources={"linkedin": 25, "greenhouse": 15, "careers_page": 10},
    )
    defaults.update(kwargs)
    return RunSummary(**defaults)


# ── send_message ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_send_message_returns_false_when_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert await send_message("hello") is False


@pytest.mark.asyncio
@respx.mock
async def test_send_message_returns_true_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    assert await send_message("hello") is True


@pytest.mark.asyncio
@respx.mock
async def test_send_message_returns_false_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        return_value=httpx.Response(429, text="Too Many Requests")
    )
    assert await send_message("hello") is False


@pytest.mark.asyncio
@respx.mock
async def test_send_message_returns_false_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=httpx.TimeoutException("timeout")
    )
    assert await send_message("hello") is False


# ── send_instant_alert ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_instant_alert_skipped_below_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_ALERT_THRESHOLD", "0.7")
    job = make_job(relevance_score=0.5)
    result = await send_instant_alert(job)
    assert result is False


@pytest.mark.asyncio
@respx.mock
async def test_instant_alert_sent_above_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    monkeypatch.setenv("TELEGRAM_ALERT_THRESHOLD", "0.7")
    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    job = make_job(relevance_score=0.87)
    result = await send_instant_alert(job)
    assert result is True


@pytest.mark.asyncio
@respx.mock
async def test_instant_alert_contains_job_details(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    monkeypatch.setenv("TELEGRAM_ALERT_THRESHOLD", "0.7")

    sent_bodies: list[dict] = []

    def capture(request, *args, **kwargs):
        import json
        sent_bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(side_effect=capture)
    job = make_job(relevance_score=0.9)
    await send_instant_alert(job)

    assert sent_bodies, "No message was sent"
    text = sent_bodies[0]["text"]
    assert "DevOps Engineer" in text
    assert "monday.com" in text
    assert "Tel Aviv" in text


# ── send_digest ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_digest_sent_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    result = await send_digest(make_summary())
    assert result is True


@pytest.mark.asyncio
@respx.mock
async def test_digest_shows_local_israel_time_not_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """ILS-039: started_at is stored as UTC (agents/orchestrator.py) — the digest must
    display it converted to Asia/Jerusalem local time, not the raw UTC value. A run
    stored as 05:00 UTC in July (IDT, UTC+3) must display as 08:00."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    result = await send_digest(make_summary(started_at="2026-07-23T05:00:00Z"))

    assert result is True
    assert "08:00" in captured["text"]
    assert "05:00" not in captured["text"]


@pytest.mark.asyncio
@respx.mock
async def test_digest_includes_zero_count_source_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Regression: a source that ran but found nothing (e.g. Greenhouse/Lever on a quiet
    day) must still get a count line in the digest — previously `if count > 0`
    silently hid any source sitting at zero, which was indistinguishable from a
    source that never ran at all.
    """
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post(f"https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    summary = make_summary(sources={"linkedin": 25, "greenhouse": 0, "lever": 0})
    result = await send_digest(summary)

    assert result is True
    assert "greenhouse: 0" in captured["text"]
    assert "lever: 0" in captured["text"]


@pytest.mark.asyncio
async def test_digest_returns_false_when_no_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    result = await send_digest(make_summary())
    assert result is False


@pytest.mark.asyncio
@respx.mock
async def test_digest_flags_degraded_companies(monkeypatch: pytest.MonkeyPatch) -> None:
    """ILS-030: companies at consecutive_failures >= 3 must be flagged in the digest
    itself, not left dashboard-only — a working signal sitting unnoticed (ILS-028)
    was the actual failure mode this replaces."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    summary = make_summary(degraded_companies=["Armis", "Cellebrite"])
    result = await send_digest(summary)

    assert result is True
    assert "2 companies have been failing to scrape repeatedly" in captured["text"]
    assert "Armis" in captured["text"]
    assert "Cellebrite" in captured["text"]


@pytest.mark.asyncio
@respx.mock
async def test_digest_flags_single_degraded_company_singular(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ILS-039: a single degraded company must use singular phrasing ('Armis has
    been failing...'), not '1 companies'."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    result = await send_digest(make_summary(degraded_companies=["Armis"]))

    assert result is True
    assert "Armis has been failing to scrape repeatedly" in captured["text"]
    assert "1 companies" not in captured["text"]
    assert "1 company" not in captured["text"]  # singular form omits the count entirely


@pytest.mark.asyncio
@respx.mock
async def test_digest_omits_degraded_section_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression guard: no degraded companies means no section at all, matching
    the existing conditional-section pattern (expired_str, cost_str)."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    result = await send_digest(make_summary(degraded_companies=[]))

    assert result is True
    assert "failing to scrape repeatedly" not in captured["text"]


# ── send_tailor_complete ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tailor_complete_notification_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """send_tailor_complete sends message containing job title, filename, score, regenerate command"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="monday.com",
        output_path=Path("analyses/job_42_monday_devops.docx"),
        template="devops",
        job_score=0.87,
        job_id=42,
        url=None,
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "DevOps Engineer" in text
    assert "monday.com" in text
    assert "job_42_monday_devops.docx" in text
    assert "0.87" in text
    assert "--job-id 42" in text


@pytest.mark.asyncio
async def test_tailor_complete_html_escaping(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTML-special chars in title, company, filename are escaped — bare & would cause Telegram HTTP 400"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps & Cloud <AWS>",
        company="AT&T",
        output_path=Path("analyses/job_7_at&t_devops.docx"),
        template="devops",
        job_score=0.9,
        job_id=7,
        url=None,
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "&amp;" in text
    assert "AT&amp;T" in text
    assert "DevOps &amp; Cloud" in text
    assert "at&amp;t_devops.docx" in text
    assert "AT&T" not in text.replace("AT&amp;T", "")
    assert "<AWS>" not in text


@pytest.mark.asyncio
async def test_tailor_complete_zero_score_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    """job_score=0.0 is displayed, not suppressed (falsy-zero regression)"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="Acme",
        output_path=Path("analyses/job_1_acme_devops.docx"),
        template="devops",
        job_score=0.0,
        job_id=1,
        url=None,
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "0.00" in text


@pytest.mark.asyncio
async def test_instant_alert_html_escaping(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTML-special chars in job title and company are escaped in instant alert"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    job = make_job(
        title="Staff Engineer <Platform>",
        company_name="R&D Corp",
        relevance_score=0.9,
    )
    await send_instant_alert(job)

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "&amp;" in text
    assert "R&amp;D Corp" in text
    assert "&lt;Platform&gt;" in text
    assert "<Platform>" not in text
    assert "R&D Corp" not in text.replace("R&amp;D Corp", "")


@pytest.mark.asyncio
async def test_tailor_complete_url_path_regen(monkeypatch: pytest.MonkeyPatch) -> None:
    """When job_id is None and url is provided, regen command uses --url not --job-id"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="Acme",
        output_path=Path("analyses/job_url_acme_devops.docx"),
        template="devops",
        job_score=0.8,
        job_id=None,
        url="https://acme.com/jobs/123",
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "--url" in text
    assert "acme.com/jobs/123" in text
    assert "--job-id" not in text


@pytest.mark.asyncio
async def test_tailor_complete_no_score_omits_score_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """When job_score is None, score line is absent from the message"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="Acme",
        output_path=Path("analyses/job_url_acme_devops.docx"),
        template="devops",
        job_score=None,
        job_id=None,
        url="https://acme.com/jobs/123",
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "score" not in text.lower()
    assert "⭐" not in text


@pytest.mark.asyncio
async def test_tailor_complete_url_with_ampersand_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    """URL containing & is html-escaped in the --url regen command (telegram.py:132)"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="Acme",
        output_path=Path("analyses/job_url_acme.docx"),
        template="devops",
        job_score=0.8,
        job_id=None,
        url="https://acme.com/jobs?role=devops&location=israel",
        base_template=None,
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "&amp;" in text
    assert "role=devops&amp;location=israel" in text
    assert "role=devops&location=israel" not in text.replace("role=devops&amp;location=israel", "")


@pytest.mark.asyncio
async def test_tailor_complete_base_template_in_regen(monkeypatch: pytest.MonkeyPatch) -> None:
    """When base_template is set, --base flag is appended to the regenerate command"""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("notifications.telegram.send_message", mock_send)

    await send_tailor_complete(
        job_title="DevOps Engineer",
        company="Acme",
        output_path=Path("analyses/job_42_acme_devops.docx"),
        template="nvidia",
        job_score=0.75,
        job_id=42,
        url=None,
        base_template="nvidia",
    )

    mock_send.assert_called_once()
    text = mock_send.call_args[0][0]
    assert "--base nvidia" in text


# ── ILS-036: HTML-escaping regression guard (script tag / unclosed tag) ────

SCRIPT_PAYLOAD = "<script>alert(1)</script>"
UNCLOSED_TAG_PAYLOAD = "<b>Unclosed"


@pytest.mark.asyncio
@respx.mock
async def test_instant_alert_script_and_unclosed_tag_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scraped job title/company containing a <script> payload or an unclosed
    <b> tag must never reach Telegram unescaped — parse_mode=HTML would otherwise
    let it execute as real markup in the client."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    job = make_job(
        title=SCRIPT_PAYLOAD,
        company_name=UNCLOSED_TAG_PAYLOAD,
        relevance_score=0.9,
    )
    result = await send_instant_alert(job)

    assert result is True
    assert SCRIPT_PAYLOAD not in captured["text"]
    assert "<script>" not in captured["text"]
    assert "&lt;script&gt;" in captured["text"]
    assert "<b>Unclosed" not in captured["text"]
    assert "&lt;b&gt;Unclosed" in captured["text"]


@pytest.mark.asyncio
@respx.mock
async def test_digest_script_and_unclosed_tag_escaped_in_degraded_companies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A degraded-company name containing a <script> payload or unclosed <b> tag
    must be escaped in the digest's flag section."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    summary = make_summary(degraded_companies=[SCRIPT_PAYLOAD, UNCLOSED_TAG_PAYLOAD])
    result = await send_digest(summary)

    assert result is True
    assert SCRIPT_PAYLOAD not in captured["text"]
    assert "<script>" not in captured["text"]
    assert "&lt;script&gt;" in captured["text"]
    assert "<b>Unclosed" not in captured["text"]
    assert "&lt;b&gt;Unclosed" in captured["text"]


@pytest.mark.asyncio
@respx.mock
async def test_tailor_complete_script_and_unclosed_tag_escaped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A scraped job title/company containing a <script> payload or unclosed <b>
    tag must be escaped in the CV Tailor completion message."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    captured: dict = {}

    def capture_request(request):
        captured["text"] = json.loads(request.content)["text"]
        return httpx.Response(200, json={"ok": True})

    respx.post("https://api.telegram.org/bottest-token/sendMessage").mock(
        side_effect=capture_request
    )
    result = await send_tailor_complete(
        job_title=SCRIPT_PAYLOAD,
        company=UNCLOSED_TAG_PAYLOAD,
        output_path=Path("analyses/job_1_x_y.docx"),
        template="devops",
        job_score=0.8,
        job_id=1,
        url=None,
        base_template=None,
    )

    assert result is True
    assert SCRIPT_PAYLOAD not in captured["text"]
    assert "<script>" not in captured["text"]
    assert "&lt;script&gt;" in captured["text"]
    assert "<b>Unclosed" not in captured["text"]
    assert "&lt;b&gt;Unclosed" in captured["text"]
