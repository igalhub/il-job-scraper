"""
Unit tests for notifications/router.py — channel dispatch and config-driven selection.
Telegram channel functions are mocked — no real HTTP calls.
"""
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from notifications.router import (
    send_alert,
    send_digest,
    send_instant_alert,
    send_tailor_complete,
    send_test_ping,
)
from storage.models import JobPosting, RunSummary


def make_job() -> JobPosting:
    return JobPosting(
        company_name="monday.com",
        title="DevOps Engineer",
        job_url="https://monday.com/jobs/1",
        source="linkedin",
        relevance_score=0.85,
    )


def make_summary() -> RunSummary:
    return RunSummary(
        started_at="2026-06-17T08:00:00Z",
        completed_at="2026-06-17T08:04:00Z",
        jobs_found=10,
        jobs_new=3,
        errors=0,
        status="success",
        sources={"linkedin": 10},
    )


def _mock_channel(**overrides) -> MagicMock:
    ch = MagicMock()
    ch.send_message = AsyncMock(return_value=True)
    ch.send_digest = AsyncMock(return_value=True)
    ch.send_instant_alert = AsyncMock(return_value=True)
    ch.send_tailor_complete = AsyncMock(return_value=True)
    ch.send_test_ping = AsyncMock(return_value=True)
    for attr, val in overrides.items():
        setattr(ch, attr, val)
    return ch


@pytest.mark.asyncio
async def test_send_alert_dispatches_to_channel_send_message() -> None:
    """send_alert routes the message to ch.send_message on each configured channel."""
    ch = _mock_channel()
    with patch("notifications.router._channels", return_value=[ch]):
        await send_alert("⚠️ something failed", level="warning")
    ch.send_message.assert_called_once_with("⚠️ something failed")


@pytest.mark.asyncio
async def test_send_digest_dispatches_and_returns_true_on_success() -> None:
    """send_digest routes to ch.send_digest and returns True when channel succeeds."""
    ch = _mock_channel()
    with patch("notifications.router._channels", return_value=[ch]):
        result = await send_digest(make_summary())
    ch.send_digest.assert_called_once()
    assert result is True


@pytest.mark.asyncio
async def test_send_instant_alert_dispatches_and_returns_true() -> None:
    """send_instant_alert routes to ch.send_instant_alert."""
    ch = _mock_channel()
    with patch("notifications.router._channels", return_value=[ch]):
        result = await send_instant_alert(make_job())
    ch.send_instant_alert.assert_called_once()
    assert result is True


@pytest.mark.asyncio
async def test_send_tailor_complete_dispatches_kwargs() -> None:
    """send_tailor_complete forwards all kwargs to ch.send_tailor_complete."""
    ch = _mock_channel()
    kwargs = dict(
        job_title="DevOps Engineer",
        company="monday.com",
        output_path=Path("analyses/job_1.docx"),
        template="devops",
        job_score=0.9,
        job_id=1,
        url=None,
        base_template=None,
    )
    with patch("notifications.router._channels", return_value=[ch]):
        await send_tailor_complete(**kwargs)
    ch.send_tailor_complete.assert_called_once_with(**kwargs)


@pytest.mark.asyncio
async def test_send_test_ping_dispatches_and_returns_true() -> None:
    """send_test_ping routes to ch.send_test_ping."""
    ch = _mock_channel()
    with patch("notifications.router._channels", return_value=[ch]):
        result = await send_test_ping()
    ch.send_test_ping.assert_called_once()
    assert result is True


@pytest.mark.asyncio
async def test_unknown_channel_skipped_no_raise() -> None:
    """A channel name with no corresponding module logs an error and does not raise."""
    settings_with_bad_channel = {"notifications": {"channels": ["nonexistent_channel"]}}
    with patch("notifications.router.load_settings", return_value=settings_with_bad_channel):
        # Should complete without raising, dispatching to zero channels
        await send_alert("test")
        result = await send_digest(make_summary())
    assert result is False
