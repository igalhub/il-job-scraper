from config.validation import is_placeholder_value


def test_known_placeholders_detected() -> None:
    for value in (
        "your_token_here",
        "your_key_here",
        "your_bot_token_here",
        "your_chat_id_here",
    ):
        assert is_placeholder_value(value) is True


def test_empty_string_is_placeholder() -> None:
    assert is_placeholder_value("") is True


def test_none_is_placeholder() -> None:
    assert is_placeholder_value(None) is True


def test_real_apify_token_not_flagged() -> None:
    assert is_placeholder_value("apify_api_AbCdEf1234567890gHiJkLmNoPqRsTuV") is False


def test_real_anthropic_key_not_flagged() -> None:
    assert is_placeholder_value("sk-ant-api03-AbCdEf1234567890-gHiJkLmNoPqRsTuVwXyZ") is False


def test_real_telegram_bot_token_not_flagged() -> None:
    assert is_placeholder_value("123456789:AAHwOaBc-DeFgHiJkLmNoPqRsTuVwXyZaBc") is False


def test_real_telegram_chat_id_not_flagged() -> None:
    assert is_placeholder_value("987654321") is False


def test_substring_of_placeholder_not_flagged() -> None:
    """Exact-match only — a value merely containing a placeholder must not be flagged."""
    assert is_placeholder_value("your_token_here_but_edited") is False


def test_placeholder_with_trailing_comment_not_flagged() -> None:
    """Regression guard for the ILS-033 shape: a placeholder value with a trailing inline
    comment appended is NOT an exact match — exact-match-only means this edge case is not
    caught by this helper (unlike a broader substring heuristic would). This pins the known,
    accepted scope boundary rather than silently assuming broader coverage."""
    assert is_placeholder_value("your_key_here   # optional — leave blank...") is False
