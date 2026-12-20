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


def test_qualified_claim_preserves_complete_source_propositions():
    from src.eka.knowledge_grounding import customer_wording

    first = "Team members receive up to 100% of their weekly pay."
    qualifier = "If statutory leave pay applies, the employer supplements it to the same limit."
    quote = first + " " + qualifier

    assert customer_wording(quote, quote, quote)
    assert not customer_wording(first, first, quote)
    assert not customer_wording(quote.replace("100%", "120%"), quote, quote)


def test_individual_record_guidance_requires_exact_read_only_action():
    from src.eka.framework_profiles import question_policy

    question = "Has the shop approved free shipping for my order?"
    source = (
        "Free shipping depends on the seller's checkout rules. "
        "Check the shop's shipping options at checkout before placing an order."
    )
    policy = question_policy(WIX, question, guidance=True)
    assert policy.guidance and policy.message
    assert question_policy(WIX, question).outcome == "abstained"
    evidence_id = "a" * 64
    raw = {
        "outcome": "partial",
        "message": "",
        "claims": [{"segment_id": evidence_id, "text": source, "quote": source}],
    }
    rows = [{"evidence_id": evidence_id, "excerpt": source}]
    claims, _, _, _ = _customer_result(raw, rows, question, guidance=True)
    assert claims and claims[0].text == source
    raw["claims"][0]["text"] = "Free shipping has been approved for your order."
    claims, _, reason, _ = _customer_result(raw, rows, question, guidance=True)
    assert not claims and reason == "unverified_grounding"


def test_live_gemini_requires_published_scope_before_reading_credential(monkeypatch, tmp_path):
    from src.eka.framework_gemini import PaidGeminiWire

    def forbidden(*_):
        raise AssertionError("Credential lookup before an approved scope")

    monkeypatch.setattr("src.eka.framework_gemini.os.getenv", forbidden)
    with pytest.raises(ValueError, match="No live Gemini grant"):
        PaidGeminiWire.open(tmp_path / "scope.json")


def test_citation_publication_rejects_scope_round_trip(tmp_path):
    control = RecordingControl(
        tmp_path / CUSTOMER_SCOPE.directory, 128, "browser", scope=CUSTOMER_SCOPE
    )
    try:
        session = "signed-in"
        control.sign_in(session)
        epoch = control.authorize_evidence("aster-operator", EMPLOYEE, session)
        control.summary(session, WIX)
        control.summary(session, EMPLOYEE)
        with pytest.raises(CampaignFailure):
            control.authorize_evidence("aster-operator", EMPLOYEE, session, epoch=epoch)
    finally:
        control.close()


def test_mixed_location_parental_filing_chunk_remains_excluded():
    from src.eka.knowledge_applicability import PARENTAL_FILING, segment_applicable

    question = "How do I submit a parental leave request as a US employee?"
    row = {"title": "Leave", "section": ["Parental Leave", "How to initiate"]}
    us = "**USA and Canada:** Please submit your Parental Leave request to the benefits portal."
    mixed = (
        "Notify your manager when comfortable.\n\n"
        + us
        + ("\n\n**Other locations:** Enter leave in a different system.")
    )
    assert segment_applicable(PARENTAL_FILING, question, row, us)
    assert not segment_applicable(PARENTAL_FILING, question, row, mixed)


def test_paid_gemini_reply_version_binding():
    from types import SimpleNamespace

    from src.eka.framework_gemini import PaidGeminiWire
    from src.eka.knowledge import ROUTINE
    from src.eka.portfolio_hosted import PROFILE

    wire = object.__new__(PaidGeminiWire)
    wire.scope = SimpleNamespace(embedding_model_version=PROFILE.name, model_version=ROUTINE)
    wire._check_reply_version({}, "embedding", 1)
    wire._check_reply_version({"modelVersion": ROUTINE}, "generation", 1)
    with pytest.raises(CampaignFailure) as wrong_embedding:
        wire._check_reply_version({"modelVersion": ROUTINE}, "embedding", 1)
    assert wrong_embedding.value.reason == "protocol"
    with pytest.raises(CampaignFailure) as absent_generation:
        wire._check_reply_version({}, "generation", 1)
    assert absent_generation.value.reason == "protocol"
