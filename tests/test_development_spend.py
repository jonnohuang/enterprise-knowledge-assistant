from contextlib import closing

import pytest

from eka import development
from eka import development_spend as spend
from eka.development import DevelopmentUsage
from eka.egress import CampaignFailure

MODEL = "gemini-3.1-flash-lite"


def test_paid_hold_rolls_forward_only_with_reported_usage(tmp_path, monkeypatch):
    usage = DevelopmentUsage(tmp_path)
    now = spend.START + 120
    monkeypatch.setattr(development, "time", lambda: now)
    monkeypatch.setattr(development, "monotonic", lambda: now)
    with closing(usage.connect()) as db, db:
        db.execute("INSERT INTO development_spending_window VALUES(1,?)", (spend.WINDOW,))
        db.execute("INSERT INTO development_billed_output_limit VALUES(?,65536)", (MODEL,))
    attempt = usage.reserve(MODEL, "generateContent", now + 20, None, input_tokens=1500)
    with closing(usage.connect()) as db:
        top = spend.cost(1500, 65536 + 512)
        assert db.execute("SELECT accounted FROM development_spend").fetchone() == (top,)
    usage.finish(attempt, now, None, "timeout", {}, (None, None), None)
    restarted = DevelopmentUsage(tmp_path, require_existing=True)
    monkeypatch.setattr(spend, "CAP_NANO_USD", top * 2 - 1)
    with pytest.raises(CampaignFailure) as denied:
        restarted.reserve(MODEL, "generateContent", now + 20, None, input_tokens=1500)
    assert denied.value.reason == "spend_limit"
    reported = spend.read_usage(
        {
            "usageMetadata": {
                "promptTokenCount": 50,
                "candidatesTokenCount": 15,
                "thoughtsTokenCount": 9,
                "totalTokenCount": 74,
            }
        },
        False,
    )
    usage.finish(attempt, now, 200, "ok", {}, (50, 24), MODEL, reported)
    with closing(usage.connect()) as db:
        assert db.execute("SELECT accounted,reported_output FROM development_spend").fetchone() == (
            spend.cost(50, 24),
            24,
        )
    now = spend.END
    with pytest.raises(CampaignFailure) as denied:
        restarted.reserve(MODEL, "generateContent", now + 20, None, input_tokens=1500)
    assert denied.value.reason == "spend_expired"


def test_missing_bound_and_untracked_attempt_fail_closed(tmp_path, monkeypatch):
    usage = DevelopmentUsage(tmp_path)
    now = spend.START + 120
    monkeypatch.setattr(development, "time", lambda: now)
    monkeypatch.setattr(development, "monotonic", lambda: now)
    with closing(usage.connect()) as db, db:
        db.execute("INSERT INTO development_spending_window VALUES(1,?)", (spend.WINDOW,))
    with pytest.raises(CampaignFailure) as denied:
        usage.reserve(MODEL, "generateContent", now + 20, None, input_tokens=100)
    assert denied.value.reason == "spend_model_unverified"
    with closing(usage.connect()) as db, db:
        db.execute(
            "INSERT INTO development_attempt(day,started,model,method) VALUES('day',?,?,?)",
            (now, MODEL, "generateContent"),
        )
    with pytest.raises(CampaignFailure) as denied:
        usage.reserve(MODEL, "metadata", now + 20, None, input_tokens=0)
    assert denied.value.reason == "spend_unreconciled"


def test_standing_transport_cannot_switch_to_an_untracked_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "sbx-cs-synthetic-test")
    monkeypatch.setattr(development, "_sandbox_proxy", lambda: None)
    monkeypatch.setattr(development, "check_curl", lambda: None)
    DevelopmentUsage(tmp_path)
    with pytest.raises(ValueError, match="existing shared ledger"):
        development.DevelopmentTransport.from_env(existing_state=tmp_path)
