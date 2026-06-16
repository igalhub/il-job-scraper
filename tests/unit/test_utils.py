from datetime import datetime, timezone

import pytest

from scrapers.utils import is_hebrew_title, parse_relative_date

BASE = datetime(2026, 6, 17, 8, 0, 0, tzinfo=timezone.utc)


# --- parse_relative_date ---

def test_today_english() -> None:
    assert parse_relative_date("today", BASE) == "2026-06-17T08:00:00Z"


def test_today_hebrew() -> None:
    assert parse_relative_date("היום", BASE) == "2026-06-17T08:00:00Z"


def test_yesterday_english() -> None:
    assert parse_relative_date("yesterday", BASE) == "2026-06-16T08:00:00Z"


def test_yesterday_hebrew() -> None:
    assert parse_relative_date("אתמול", BASE) == "2026-06-16T08:00:00Z"


def test_n_days_ago_english() -> None:
    assert parse_relative_date("3 days ago", BASE) == "2026-06-14T08:00:00Z"


def test_n_days_ago_hebrew() -> None:
    assert parse_relative_date("לפני 3 ימים", BASE) == "2026-06-14T08:00:00Z"


def test_a_week_ago_english() -> None:
    assert parse_relative_date("a week ago", BASE) == "2026-06-10T08:00:00Z"


def test_a_week_ago_hebrew() -> None:
    assert parse_relative_date("לפני שבוע", BASE) == "2026-06-10T08:00:00Z"


def test_two_weeks_ago_english() -> None:
    assert parse_relative_date("2 weeks ago", BASE) == "2026-06-03T08:00:00Z"


def test_a_month_ago_english() -> None:
    assert parse_relative_date("a month ago", BASE) == "2026-05-18T08:00:00Z"


def test_a_month_ago_hebrew() -> None:
    assert parse_relative_date("לפני חודש", BASE) == "2026-05-18T08:00:00Z"


def test_fallback_on_unparseable() -> None:
    assert parse_relative_date("blarg", BASE) == "2026-06-17T08:00:00Z"


def test_fallback_on_empty_string() -> None:
    assert parse_relative_date("", BASE) == "2026-06-17T08:00:00Z"


def test_fallback_on_none_like_empty() -> None:
    assert parse_relative_date("   ", BASE) == "2026-06-17T08:00:00Z"


def test_absolute_date_iso() -> None:
    result = parse_relative_date("2026-06-10", BASE)
    assert result == "2026-06-10T00:00:00Z"


def test_does_not_raise_on_garbage() -> None:
    result = parse_relative_date("!@#$%^&*()", BASE)
    assert result == "2026-06-17T08:00:00Z"


def test_1_day_ago() -> None:
    assert parse_relative_date("1 day ago", BASE) == "2026-06-16T08:00:00Z"


def test_just_now() -> None:
    assert parse_relative_date("just now", BASE) == "2026-06-17T08:00:00Z"


# --- is_hebrew_title ---

def test_hebrew_title_returns_true() -> None:
    assert is_hebrew_title("מפתח תוכנה בכיר") is True


def test_english_title_returns_false() -> None:
    assert is_hebrew_title("DevOps Engineer") is False


def test_mixed_title_returns_false() -> None:
    assert is_hebrew_title("DevOps מהנדס") is False


def test_empty_string_returns_false() -> None:
    assert is_hebrew_title("") is False
