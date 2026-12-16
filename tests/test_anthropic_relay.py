import json
import sqlite3
import subprocess
import sys
from time import monotonic

import pytest

from src.eka import anthropic_messages as messages
from src.eka import anthropic_runtime as relay
from src.eka.local_rag import LocalRAG, _SinglePlan
from src.eka.query import InvalidGeneration


def envelope(text='{"color":"blue"}', *, input_tokens=160, output_tokens=12):
    return {
        "model": messages.MODEL,
        "type": "message",
        "stop_reason": "end_turn",
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }


def dispatch(relay_instance, body=None):
    return relay_instance.synthetic(
        "anthropic",
        messages.HOST,
        messages.PATH,
        messages.API_VERSION,
        messages.synthetic_request() if body is None else body,
    )


def test_synthetic_allowlist_and_persistent_single_attempt(tmp_path):
    ledger = relay.Ledger(tmp_path / "relay" / "budget.sqlite")
    ledger.create()
    calls = []

    def local_exchange(body):
        assert body == messages.synthetic_request()
        calls.append(body)
        return 200, json.dumps(envelope()).encode()

    instance = relay.Relay(ledger, local_exchange)
    with pytest.raises(relay.Denied, match="allowlist"):
        dispatch(instance, b'{"model":"claude-haiku-5-5","temperature":0}')
    with pytest.raises(relay.Denied, match="allowlist"):
        instance.synthetic("anthropic", messages.HOST, "/v1/other", messages.API_VERSION, b"")
    assert ledger.status()["attempts"] == 0 and not calls
    assert dispatch(instance) == {"result": "verified"}
    restarted = relay.Ledger(ledger.path)
    assert restarted.status() == {
        "attempts": 1,
        "accounted_nano_usd": 160 * relay.INPUT_RATE + 12 * relay.OUTPUT_RATE,
        "unresolved_nano_usd": 0,
        "halted": False,
    }
    with pytest.raises(relay.Denied, match="already reserved"):
        dispatch(relay.Relay(restarted, local_exchange))
    assert len(calls) == 1


def test_budget_denial_hold_and_anomalous_settlement(tmp_path):
    capped = relay.Ledger(tmp_path / "cap" / "budget.sqlite")
    capped.create()
    with sqlite3.connect(capped.path) as db:
        db.execute(
            "INSERT INTO attempts VALUES ('earlier', 0, ?, ?, 0, 0, 'settled')",
            (relay.CAP_NANO_USD, relay.CAP_NANO_USD),
        )
    with pytest.raises(relay.Denied, match="budget"):
        capped.reserve()
    unresolved = relay.Ledger(tmp_path / "unresolved" / "budget.sqlite")
    unresolved.create()
    with pytest.raises(relay.Denied, match="reservation retained"):
        dispatch(relay.Relay(unresolved, lambda _: (503, b"{}")))
    assert unresolved.status()["unresolved_nano_usd"] == relay.SMOKE_NANO_USD
    with pytest.raises(relay.Denied, match="usage exceeded"):
        unresolved.settle(envelope(input_tokens=3000))
    assert unresolved.status()["halted"]


def test_structured_adapter_keeps_application_validation():
    def recorded_wire_output(body, deadline):
        assert deadline > monotonic()
        payload = json.loads(body)
        assert set(payload) == {
            "model",
            "system",
            "messages",
            "max_tokens",
            "output_config",
            "thinking",
            "service_tier",
            "inference_geo",
        }
        assert payload["output_config"]["format"]["type"] == "json_schema"
        # An extra field could slip past a provider or a faulty relay.
        text = '{"kind":"documentation","parts":[],"audience":"general","extra":true}'
        return json.dumps(envelope(text)).encode()

    model = messages.AnthropicGenerator(recorded_wire_output)
    with pytest.raises(InvalidGeneration):
        LocalRAG(model)._complete(_SinglePlan, "Plan", {}, monotonic() + 5, 32)
    with pytest.raises(ValueError, match="Invalid structured JSON"):
        messages.response_object(envelope('{"color":"blue","color":"green"}'))


def test_native_transport_uses_only_host_proxy_and_sentinel(monkeypatch):
    monkeypatch.setattr(relay, "_sandbox_only", lambda: None)
    monkeypatch.setattr(relay, "_sandbox_proxy", lambda: "http://gateway.docker.internal:3128")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-value-that-must-not-be-inherited")
    calls = []

    def recorded_curl(argv, *, input, env, **kwargs):
        calls.append(input)
        assert argv[:4] == ["/usr/bin/curl", "--disable", "--config", "-"]
        assert argv[argv.index("--proxy") + 1] == "http://gateway.docker.internal:3128"
        assert argv[argv.index("--noproxy") + 1] == ""
        assert argv[argv.index("--retry") + 1] == "0"
        assert argv[argv.index("--proto") + 1] == "=https"
        assert env == {"PATH": "/usr/bin:/bin"}
        assert b"x-api-key: proxy-managed" in input
        assert b"synthetic-value-that-must-not-be-inherited" not in input
        assert b"anthropic-version: 2026-10-21" in input
        return subprocess.CompletedProcess(argv, 0, b"{}\n200")

    monkeypatch.setattr(relay.subprocess, "run", recorded_curl)
    with pytest.raises(relay.Denied, match="outside the allowlist"):
        relay._exchange("/v1/messages", b'{"arbitrary":true}', approval=relay.APPROVAL)
    assert relay._exchange(relay._MODEL_PATH) == (200, b"{}")
    assert b"/v1/models/claude-haiku-5-5" in calls[0] and b"data-binary" not in calls[0]
    assert relay._exchange(
        messages.PATH, messages.synthetic_request(), approval=relay.APPROVAL
    ) == (200, b"{}")
    assert b"/v1/messages" in calls[1] and b"data-binary" in calls[1]
    assert len(calls) == 2


def test_messages_synthetic_policy_and_unsupported_charges():
    request = messages.json_object(messages.synthetic_request())
    assert request["service_tier"] == "standard_only"
    assert request["inference_geo"] == "global"
    assert request["thinking"] == {"type": "disabled"}
    assert request["max_tokens"] == 64
    assert request.keys().isdisjoint({"temperature", "top_p", "top_k", "tools", "stream"})
    for extra in (
        {"service_tier": "priority"},
        {"inference_geo": "us"},
        {"cache_read_input_tokens": 1},
        {"server_tool_use": {"web_search_requests": 1}},
    ):
        response = envelope()
        response["usage"].update(extra)
        with pytest.raises(ValueError, match="Unexpected Anthropic"):
            messages.response_usage(response)


def test_paid_entry_point_requires_approval_before_access():
    result = subprocess.run(
        [sys.executable, "-B", "-m", "scripts.anthropic_relay", "smoke"],
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 1 and result.stdout == b""
    assert result.stderr.strip() == b"Explicit owner authorization is required for paid dispatch"
    with pytest.raises(relay.Denied, match="Explicit owner authorization"):
        relay._exchange(messages.PATH, messages.synthetic_request())
