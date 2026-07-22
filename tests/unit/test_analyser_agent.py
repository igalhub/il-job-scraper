from agents.analyser_agent import _safe_slug


def test_safe_slug_strips_path_traversal_dotdot_slash() -> None:
    assert "/" not in _safe_slug("../../etc/passwd")
    assert ".." not in _safe_slug("../../etc/passwd")


def test_safe_slug_strips_windows_path_traversal() -> None:
    result = _safe_slug("..\\..\\windows\\system32")
    assert "\\" not in result
    assert ".." not in result


def test_safe_slug_strips_absolute_unix_path() -> None:
    result = _safe_slug("/etc/passwd")
    assert "/" not in result


def test_safe_slug_strips_absolute_windows_path() -> None:
    result = _safe_slug("C:\\Windows\\System32")
    assert "\\" not in result
    assert ":" not in result


def test_safe_slug_strips_null_byte() -> None:
    result = _safe_slug("evil\x00name")
    assert "\x00" not in result


def test_safe_slug_strips_other_non_alphanumeric() -> None:
    result = _safe_slug("Company; Name & Co.!$#")
    assert result.isalnum() or "_" in result
    assert all(c.isalnum() or c == "_" for c in result)


def test_safe_slug_never_contains_dangerous_chars_across_inputs() -> None:
    dangerous_inputs = [
        "../../../etc/passwd",
        "..\\..\\..\\windows",
        "/root/.ssh/id_rsa",
        "..%2F..%2Fetc%2Fpasswd",
        "company/../../secrets",
        "\x00\x00\x00",
    ]
    for text in dangerous_inputs:
        result = _safe_slug(text)
        assert "/" not in result, f"{text!r} -> {result!r} contains /"
        assert "\\" not in result, f"{text!r} -> {result!r} contains backslash"
        assert ".." not in result, f"{text!r} -> {result!r} contains .."


def test_safe_slug_empty_or_fully_stripped_input_returns_fallback() -> None:
    assert _safe_slug("") == "unknown"
    assert _safe_slug("../../../") == "unknown"
    assert _safe_slug(None) == "unknown"


def test_safe_slug_respects_max_len() -> None:
    result = _safe_slug("a" * 100, max_len=20)
    assert len(result) <= 20
