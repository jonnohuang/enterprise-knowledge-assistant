from unittest.mock import patch

import pytest

from src.eka.egress import CampaignFailure
from src.eka.framework_recording import CUSTOMER_SCOPE, RecordingControl
from src.eka.framework_recovery import _customer_result
from src.eka.knowledge import EMPLOYEE, WIX


def test_citation_reopening_requires_current_profile_and_grant(tmp_path):
    control = RecordingControl(
        tmp_path / CUSTOMER_SCOPE.directory, 128, "browser", scope=CUSTOMER_SCOPE
    )
    try:
        control.sign_in("first-session")
        control.authorize_evidence("aster-operator", EMPLOYEE, "first-session")
        control.summary("first-session", WIX)
        with pytest.raises(CampaignFailure):
            control.authorize_evidence("aster-operator", EMPLOYEE, "first-session")
        with pytest.raises(CampaignFailure):
            control.authorize_evidence("aster-operator", WIX, "replaced-session")
        control.authorize_evidence("aster-operator", WIX, "first-session")
        with patch("src.eka.framework_recording.time", return_value=control.expires_at):
            with pytest.raises(CampaignFailure):
                control.authorize_evidence("aster-operator", WIX, "first-session")
    finally:
        control.close()


def test_bearer_reopening_checks_grant_expiry(tmp_path):
    control = RecordingControl(
        tmp_path / CUSTOMER_SCOPE.directory, 128, "bearer", scope=CUSTOMER_SCOPE
    )
    try:
        control.authorize_evidence("aster-operator", WIX, None)
        with patch("src.eka.framework_recording.time", return_value=control.expires_at):
            with pytest.raises(CampaignFailure):
                control.authorize_evidence("aster-operator", WIX, None)
    finally:
        control.close()


def test_customer_draft_rejects_quote_that_does_not_support_claim():
    key = "a" * 64
    quote = "Open the calendar before changing the appointment."
    rows = [{"evidence_id": key, "excerpt": quote}]
    raw = {
        "outcome": "partial",
        "message": "",
        "claims": [{"segment_id": key, "text": quote, "quote": quote}],
    }
    claims, outcome, _, _ = _customer_result(raw, rows, "How do I change the appointment?")
    assert outcome == "partial" and len(claims) == 1
    raw["claims"][0]["text"] = "Close the calendar before changing the appointment."
    claims, outcome, reason, _ = _customer_result(raw, rows, "How do I change the appointment?")
    assert not claims and outcome == "abstained" and reason == "unverified_grounding"
