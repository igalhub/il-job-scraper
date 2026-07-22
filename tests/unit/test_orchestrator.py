from unittest.mock import patch

from agents.orchestrator import _estimate_cost

# ── _estimate_cost (ILS-027) ─────────────────────────────────────────────────
# Apify bills per-result ($0.001/result, cost_per_result in settings.yaml), not per
# query. Regression tests guard against the previous bug where cost was a flat
# per-query estimate that never reflected actual LinkedIn result volume.

_SETTINGS_WITH_COST = {"apify": {"cost_per_result": 0.001, "min_balance_usd": 1.0}}


def test_cost_scales_with_linkedin_result_count() -> None:
    with patch("agents.orchestrator.load_settings", return_value=_SETTINGS_WITH_COST):
        low = _estimate_cost(linkedin_results=10, new_jobs_scored=0)
        high = _estimate_cost(linkedin_results=100, new_jobs_scored=0)
    assert high["apify"] > low["apify"]
    assert low["apify"] == 0.01
    assert high["apify"] == 0.1


def test_cost_is_zero_when_no_linkedin_results() -> None:
    """Covers both LinkedIn disabled and LinkedIn not attempted this run (single-agent runs)."""
    with patch("agents.orchestrator.load_settings", return_value=_SETTINGS_WITH_COST):
        cost = _estimate_cost(linkedin_results=0, new_jobs_scored=0)
    assert cost["apify"] == 0.0


def test_cost_uses_configured_cost_per_result() -> None:
    settings = {"apify": {"cost_per_result": 0.005, "min_balance_usd": 1.0}}
    with patch("agents.orchestrator.load_settings", return_value=settings):
        cost = _estimate_cost(linkedin_results=20, new_jobs_scored=0)
    assert cost["apify"] == 0.1


def test_claude_cost_still_scales_with_jobs_scored() -> None:
    with patch("agents.orchestrator.load_settings", return_value=_SETTINGS_WITH_COST):
        cost = _estimate_cost(linkedin_results=0, new_jobs_scored=50)
    assert cost["claude"] == 0.005
    assert cost["total"] == 0.005
