import json
import sqlite3
import subprocess
import sys
from secrets import token_hex
from time import monotonic

import pytest

from scripts import anthropic_relay as relay
from src.eka import anthropic_messages as messages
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


@pytest.fixture
def login_keychain(tmp_path, monkeypatch):
    monkeypatch.setattr(relay, "_host_only", lambda: None)
    monkeypatch.setattr(relay.Path, "home", lambda: tmp_path)
    path = tmp_path / "Library/Keychains/login.keychain-db"
    path.parent.mkdir(parents=True)
    return path


@pytest.mark.parametrize("mode", (0o600, 0o644))
def test_login_keychain_accepts_native_file_modes(login_keychain, mode):
    login_keychain.touch(mode=mode)
    login_keychain.chmod(mode)
    assert relay.Keychain().path == login_keychain
    assert login_keychain.stat().st_mode & 0o777 == mode


@pytest.mark.parametrize("mode", (0o664, 0o646))
def test_login_keychain_rejects_non_owner_write_permissions(login_keychain, mode):
    login_keychain.touch()
    login_keychain.chmod(mode)
    with pytest.raises(relay.Denied, match="owner-controlled"):
        relay.Keychain()


def test_login_keychain_rejects_wrong_owner(login_keychain, monkeypatch):
    login_keychain.touch(mode=0o600)
    owner = login_keychain.stat().st_uid
    monkeypatch.setattr(relay.os, "geteuid", lambda: owner + 1)
    with pytest.raises(relay.Denied, match="owner-controlled"):
        relay.Keychain()


@pytest.mark.parametrize("kind", ("symlink", "symlinked_parent", "directory"))
def test_login_keychain_rejects_noncanonical_or_nonregular_paths(login_keychain, kind):
    if kind == "symlink":
        target = login_keychain.with_name("other.keychain-db")
        target.touch(mode=0o600)
        login_keychain.symlink_to(target)
    elif kind == "symlinked_parent":
        target = login_keychain.parent.rename(login_keychain.parent.with_name("Other"))
        (target / login_keychain.name).touch(mode=0o600)
        login_keychain.parent.symlink_to(target, target_is_directory=True)
    else:
        login_keychain.mkdir()
    with pytest.raises(relay.Denied, match="owner-controlled"):
        relay.Keychain()


def test_synthetic_allowlist_and_persistent_single_attempt(tmp_path, capsys):
    ledger = relay.Ledger(tmp_path / "relay" / "budget.sqlite")
    ledger.create()
    credential_canary = token_hex(24)
    calls = []

    def local_exchange(secret, body):
        assert secret == credential_canary
        assert body == messages.synthetic_request() and credential_canary.encode() not in body
        calls.append(body)
        return 200, json.dumps(envelope()).encode()

    instance = relay.Relay(ledger, lambda: credential_canary, local_exchange)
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
        dispatch(relay.Relay(restarted, lambda: credential_canary, local_exchange))
    assert len(calls) == 1
    captured = capsys.readouterr()
    assert credential_canary not in captured.out + captured.err
    assert credential_canary.encode() not in ledger.path.read_bytes()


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
        dispatch(relay.Relay(unresolved, lambda: "synthetic", lambda *_: (503, b"{}")))
    assert unresolved.status()["unresolved_nano_usd"] == relay.SMOKE_NANO_USD
    with pytest.raises(relay.Denied, match="usage exceeded"):
        unresolved.settle(envelope(input_tokens=3000))
    assert unresolved.status()["halted"]


def test_structured_adapter_keeps_application_validation():
    def recorded_wire_output(body, deadline):
        assert deadline > monotonic()
        payload = json.loads(body)
        assert set(payload) == {"model", "system", "messages", "max_tokens", "output_config"}
        assert payload["output_config"]["format"]["type"] == "json_schema"
        # An extra field could slip past a provider or a faulty relay.
        text = '{"kind":"documentation","parts":[],"audience":"general","extra":true}'
        return json.dumps(envelope(text)).encode()

    model = messages.AnthropicGenerator(recorded_wire_output)
    with pytest.raises(InvalidGeneration):
        LocalRAG(model)._complete(_SinglePlan, "Plan", {}, monotonic() + 5, 32)
    with pytest.raises(ValueError, match="Invalid structured JSON"):
        messages.response_object(envelope('{"color":"blue","color":"green"}'))


def test_disabled_entry_point_uses_no_secret_or_socket():
    result = subprocess.run(
        [sys.executable, "-B", "-m", "scripts.anthropic_relay", "smoke"],
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 1 and result.stdout == b""
    assert result.stderr.strip() == b"External dispatch is disabled"
    with pytest.raises(relay.Denied, match="dispatch is disabled"):
        relay._post("synthetic", messages.synthetic_request())
