import json
from contextlib import closing
from time import monotonic, time

import pytest

from src.eka import development_spend as spend
from src.eka.development import DevelopmentUsage
from src.eka.knowledge_gemini import (
    DISCLOSURE,
    PUBLISHED_PRICING,
    ROUTINE,
    GeminiKnowledge,
    GeminiScope,
    GeminiStructuredTransport,
)
from src.eka.local_rag import LocalRAG, _SinglePlan
from src.eka.query import InvalidGeneration


def test_gemini_structured_transport_preserves_validation_and_paid_ledger(tmp_path):
    now = int(time())
    scope = GeminiScope(
        approval=DISCLOSURE,
        workspace="eka-development-original",
        terms="gemini-paid-reviewed-public-and-synthetic",
        profiles=["employee-knowledge"],
        expires_at=now + 600,
        max_attempts=5,
        credential_binding="f" * 64,
    )
    budget = spend.CampaignBudget(
        "p2c-test",
        now - 60,
        now + 600,
        spend.CAP_NANO_USD,
        300,
        500,
        3000,
        PUBLISHED_PRICING,
    )
    usage = DevelopmentUsage(tmp_path / "ledger", sample_daily_limit=2)
    with closing(usage.connect()) as db, db:
        db.execute("INSERT INTO development_spending_window VALUES (1, ?)", (spend.WINDOW,))
        db.execute("INSERT INTO development_billed_output_limit VALUES (?, ?)", (ROUTINE, 65_536))
        db.execute(
            "CREATE TABLE portfolio_scale_attempt (attempt_id INTEGER PRIMARY KEY,"
            " reference TEXT, phase TEXT)"
        )

    def recorded_wire(url, encoded, deadline):
        assert deadline > monotonic()
        assert (
            url
            == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
        )
        body = json.loads(encoded)
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert body["generationConfig"]["responseJsonSchema"]["additionalProperties"] is False
        assert "tools" not in body
        with closing(usage.connect()) as db:
            assert db.execute(
                "SELECT reported_input IS NULL FROM development_spend"
            ).fetchone() == (1,)
        return 200, json.dumps(
            {
                "modelVersion": ROUTINE,
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {
                                    "text": '{"kind":"documentation","parts":[],"audience":"general","unexpected":true}'
                                }
                            ]
                        },
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 15,
                    "thoughtsTokenCount": 1,
                    "totalTokenCount": 116,
                },
            }
        ).encode()

    transport = GeminiStructuredTransport(
        usage,
        recorded_wire,
        ROUTINE,
        expected_version=ROUTINE,
        require_paid=True,
        authorized_end=scope.expires_at,
        budget=budget,
    )
    runtime = GeminiKnowledge(scope, transport)
    transport.validate_dispatch = transport.verify_dispatch
    transport.record_attempt = runtime.record_attempt
    runtime.register()
    details = dict(
        input_tokens=None, output_tokens=None, thinking_tokens=None, estimated_cost_usd=None
    )
    with pytest.raises(InvalidGeneration):
        LocalRAG(runtime.generator(details))._complete(
            _SinglePlan,
            "Plan.",
            {"question": "How do I check the handbook?"},
            monotonic() + 5,
            64,
        )
    assert runtime.remaining() == 4
    assert details["provider_attempts"] == 1
    assert details["thinking_tokens"] == 1
    with closing(usage.connect()) as db:
        assert db.execute(
            "SELECT reported_input,reported_output,accounted FROM development_spend"
        ).fetchone() == (100, 16, 98_000)
