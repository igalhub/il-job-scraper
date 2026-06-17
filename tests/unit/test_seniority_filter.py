"""
Additional seniority filter tests matching the brief's test spec exactly.
"""
import pytest
from agents.enrichment_agent import detect_seniority, seniority_passes


def test_jira_admin_senior_kept() -> None:
    assert seniority_passes("jira_admin", detect_seniority("Senior Jira Administrator", "")) is True


def test_jira_admin_junior_discarded() -> None:
    assert seniority_passes("jira_admin", detect_seniority("Junior Jira Admin", "")) is False


def test_devops_junior_kept() -> None:
    assert seniority_passes("devops_engineer", detect_seniority("Junior DevOps Engineer", "")) is True


def test_devops_senior_discarded() -> None:
    assert seniority_passes("devops_engineer", detect_seniority("Senior DevOps Engineer", "")) is False


def test_unknown_seniority_treated_as_mid() -> None:
    # No seniority signal → unknown → treated as mid for filtering
    seniority = detect_seniority("DevOps Engineer", "")
    assert seniority == "unknown"
    assert seniority_passes("devops_engineer", seniority) is True


def test_seniority_from_years_in_description_mid() -> None:
    assert detect_seniority("DevOps Engineer", "3-5 years experience") == "mid"


def test_seniority_from_years_in_description_senior() -> None:
    assert detect_seniority("DevOps Engineer", "7+ years of hands-on experience") == "senior"


def test_sre_junior_passes() -> None:
    assert seniority_passes("sre", detect_seniority("Junior SRE", "")) is True


def test_sre_senior_discarded() -> None:
    assert seniority_passes("sre", detect_seniority("Senior SRE", "")) is False


def test_release_engineer_any_seniority_passes() -> None:
    for title in ("Junior Release Engineer", "Release Engineer", "Senior Release Engineer"):
        seniority = detect_seniority(title, "")
        assert seniority_passes("release_engineer", seniority) is True


def test_technical_support_any_seniority_passes() -> None:
    for level in ("junior", "mid", "senior", "unknown"):
        assert seniority_passes("technical_support", level) is True


def test_jira_admin_mid_discarded() -> None:
    # "Jira Administrator" has no seniority qualifier → unknown (treated as mid) → discarded
    # jira_admin only allows senior
    seniority = detect_seniority("Jira Administrator", "")
    assert seniority_passes("jira_admin", seniority) is False
