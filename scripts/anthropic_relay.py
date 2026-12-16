"""One-shot native Anthropic connectivity check in eka-dev."""

import argparse
import json
import os
import sqlite3
from pathlib import Path

from src.eka.anthropic_messages import (
    API_VERSION,
    HOST,
    MODEL,
    PATH,
    json_object,
    synthetic_request,
)
from src.eka.anthropic_runtime import (
    _MODEL_PATH,
    APPROVAL,
    CAP_NANO_USD,
    SMOKE_NANO_USD,
    Denied,
    Ledger,
    Relay,
    _exchange,
    _sandbox_only,
)
from src.eka.gemini_http import _sandbox_proxy, check_curl


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("plan", "initialize", "verify-proxy", "status", "smoke")
    )
    parser.add_argument("--owner-approval")
    args = parser.parse_args()
    if args.command == "plan":
        print(
            json.dumps(
                {
                    "dispatch_requires_owner_approval": True,
                    "provider": "anthropic",
                    "model": MODEL,
                    "endpoint": f"https://{HOST}{PATH}",
                    "api_version": API_VERSION,
                    "attempt_limit": 1,
                    "retry_limit": 0,
                    "synthetic_hold_nano_usd": SMOKE_NANO_USD,
                    "cumulative_cap_nano_usd": CAP_NANO_USD,
                }
            )
        )
        return
    if args.command == "smoke" and args.owner_approval != APPROVAL:
        raise Denied("Explicit owner authorization is required for paid dispatch")
    _sandbox_only()
    os.umask(0o077)
    ledger = Ledger(Path.home() / ".local/share/eka/anthropic/usage.sqlite")
    if args.command == "initialize":
        ledger.create()
        print("Initialized the private sandbox Anthropic ledger")
    elif args.command == "status":
        print(json.dumps(ledger.status()))
    elif args.command == "verify-proxy":
        check_curl()
        status, raw = _exchange(_MODEL_PATH)
        if status != 200 or json_object(raw).get("id") != MODEL:
            raise Denied(f"Native model metadata verification failed (HTTP {status})")
        print(json.dumps({"model": MODEL, "metadata_status": status, "inference_sent": False}))
    else:
        check_curl()
        _sandbox_proxy()
        relay = Relay(ledger, lambda body: _exchange(PATH, body, approval=args.owner_approval))
        print(
            json.dumps(relay.synthetic("anthropic", HOST, PATH, API_VERSION, synthetic_request()))
        )


if __name__ == "__main__":
    try:
        main()
    except Denied as error:
        raise SystemExit(str(error)) from None
    except OSError, sqlite3.Error, ValueError, KeyboardInterrupt:
        raise SystemExit(
            "Relay operation failed; no request or credential will be printed"
        ) from None
