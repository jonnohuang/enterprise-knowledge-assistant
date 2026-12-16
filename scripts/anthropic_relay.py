"""One-shot native Anthropic connectivity check in eka-dev."""

import argparse
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from stat import S_IMODE
from time import time

from src.eka.anthropic_messages import (
    API_VERSION,
    HOST,
    MAX_RESPONSE_BYTES,
    MODEL,
    PATH,
    SYNTHETIC_INPUT_LIMIT,
    SYNTHETIC_OUTPUT_TOKENS,
    json_object,
    response_object,
    response_usage,
    synthetic_request,
)
from src.eka.gemini_http import _curl_value, _sandbox_proxy, check_curl

CAP_NANO_USD = 5_000_000_000
SMOKE_NANO_USD = 10_000_000
INPUT_RATE = 100
OUTPUT_RATE = 500
LONG_PROMPT_TOKENS = 100_000
LONG_INPUT_RATE = 500
LONG_OUTPUT_RATE = 2_500
TIMEOUT = 30
APPROVAL = "eka-dev:one-synthetic-anthropic-request"
_SLOT = "synthetic-messages-v1"
_MODEL_PATH = f"/v1/models/{MODEL}"
_SENTINEL = "proxy-managed"


class Denied(RuntimeError):
    pass


def _sandbox_only():
    sandbox = os.environ.get("SANDBOX_NAME") or os.environ.get("SANDBOX_VM_ID")
    if sandbox != "eka-dev" or os.geteuid() == 0 or os.uname().sysname != "Linux":
        raise Denied("Run as the standard user inside eka-dev")


class Ledger:
    """Durable Anthropic-only charges and holds, in integer nano-USD."""

    def __init__(self, path):
        self.path = path

    def create(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check_directory()
        descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)
        with closing(self._connect()) as db, db:
            db.executescript(
                "PRAGMA application_id=1162559816;"
                "CREATE TABLE attempts (slot TEXT PRIMARY KEY, started INTEGER NOT NULL,"
                " held INTEGER NOT NULL CHECK(held>0), settled INTEGER CHECK(settled>=0),"
                " input_tokens INTEGER, output_tokens INTEGER,"
                " outcome TEXT NOT NULL CHECK(outcome IN ('held','settled','halted')));"
            )

    def _check_directory(self):
        parent = self.path.parent
        details = parent.lstat()
        if (
            parent.resolve() != parent
            or not parent.is_dir()
            or details.st_uid != os.geteuid()
            or S_IMODE(details.st_mode) != 0o700
        ):
            raise Denied("Ledger directory must be canonical and owner-only")

    def _connect(self):
        self._check_directory()
        details = self.path.lstat()
        if (
            self.path.resolve() != self.path
            or not self.path.is_file()
            or details.st_uid != os.geteuid()
            or details.st_nlink != 1
            or S_IMODE(details.st_mode) != 0o600
        ):
            raise Denied("Ledger file must be canonical and owner-only")
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=2)

    @staticmethod
    def _totals(db):
        if db.execute("PRAGMA application_id").fetchone() != (1162559816,):
            raise Denied("Unexpected Anthropic ledger")
        return db.execute(
            "SELECT count(*), coalesce(sum(coalesce(settled,held)),0),"
            " coalesce(sum(CASE WHEN settled IS NULL THEN held ELSE 0 END),0),"
            " coalesce(max(outcome='halted'),0) FROM attempts"
        ).fetchone()

    def status(self):
        with closing(self._connect()) as db:
            attempts, accounted, held, halted = self._totals(db)
        return {
            "attempts": attempts,
            "accounted_nano_usd": accounted,
            "unresolved_nano_usd": held,
            "halted": bool(halted),
        }

    def reserve(self):
        bound = SYNTHETIC_INPUT_LIMIT * LONG_INPUT_RATE + SYNTHETIC_OUTPUT_TOKENS * LONG_OUTPUT_RATE
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _, accounted, _, halted = self._totals(db)
            if halted or bound > SMOKE_NANO_USD or accounted + SMOKE_NANO_USD > CAP_NANO_USD:
                raise Denied("Anthropic budget unavailable")
            if not db.execute(
                "INSERT OR IGNORE INTO attempts VALUES (?, ?, ?, NULL, NULL, NULL, 'held')",
                (_SLOT, int(time()), SMOKE_NANO_USD),
            ).rowcount:
                raise Denied("The single connectivity attempt is already reserved")

    def settle(self, envelope):
        input_tokens, output_tokens = response_usage(envelope)
        rates = (
            (LONG_INPUT_RATE, LONG_OUTPUT_RATE)
            if input_tokens > LONG_PROMPT_TOKENS
            else (INPUT_RATE, OUTPUT_RATE)
        )
        cost = input_tokens * rates[0] + output_tokens * rates[1]
        exceeded = (
            input_tokens > SYNTHETIC_INPUT_LIMIT
            or output_tokens > SYNTHETIC_OUTPUT_TOKENS
            or cost > SMOKE_NANO_USD
        )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._totals(db)
            if not db.execute(
                "UPDATE attempts SET settled=?, input_tokens=?, output_tokens=?, outcome=?"
                " WHERE slot=? AND outcome='held'",
                (cost, input_tokens, output_tokens, "halted" if exceeded else "settled", _SLOT),
            ).rowcount:
                raise Denied("Anthropic reservation is unavailable")
        if exceeded:
            raise Denied("Anthropic usage exceeded the approved bound")


class Relay:
    """Exact synthetic request allowlist. Inputs cannot select URLs or attach data."""

    def __init__(self, ledger, exchange):
        self._ledger = ledger
        self._exchange = exchange

    def synthetic(self, provider, host, path, version, body):
        if (provider, host, path, version, body) != (
            "anthropic",
            HOST,
            PATH,
            API_VERSION,
            synthetic_request(),
        ):
            raise Denied("Request is outside the reviewed synthetic allowlist")
        self._ledger.reserve()
        status, raw = self._exchange(body)
        if status != 200 or type(raw) is not bytes or len(raw) > MAX_RESPONSE_BYTES:
            raise Denied("Anthropic response unavailable; reservation retained")
        envelope = json_object(raw)
        self._ledger.settle(envelope)
        if response_object(envelope) != {"color": "blue"}:
            raise Denied("Anthropic response failed the synthetic schema")
        return {"result": "verified"}


def _exchange(path, body=None, *, approval=None):
    if path == PATH and approval != APPROVAL:
        raise Denied("Explicit owner authorization is required for paid dispatch")
    _sandbox_only()
    if (path, body) not in ((_MODEL_PATH, None), (PATH, synthetic_request())):
        raise Denied("Native proxy request outside the allowlist")
    config = (
        f"url = {_curl_value(f'https://{HOST}{path}')}\n"
        f'header = "anthropic-version: {API_VERSION}"\n'
        f'header = "x-api-key: {_SENTINEL}"\n'
    )
    if body is not None:
        config += (
            'header = "Content-Type: application/json"\n'
            f"data-binary = {_curl_value(body.decode('ascii'))}\n"
        )
    try:
        result = subprocess.run(
            [
                "/usr/bin/curl",
                "--disable",
                "--config",
                "-",
                "--proxy",
                _sandbox_proxy(),
                "--noproxy",
                "",
                "--proto",
                "=https",
                "--max-time",
                str(TIMEOUT),
                "--max-filesize",
                str(MAX_RESPONSE_BYTES),
                "--retry",
                "0",
                "--silent",
                "--write-out",
                r"\n%{http_code}",
            ],
            input=config.encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin"},
            timeout=TIMEOUT + 1,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired, ValueError:
        raise Denied("Native Anthropic proxy request unavailable") from None
    raw, _, status = result.stdout.rpartition(b"\n")
    if (
        result.returncode
        or len(raw) > MAX_RESPONSE_BYTES
        or len(status) != 3
        or not status.isdigit()
    ):
        raise Denied("Native Anthropic proxy response unavailable")
    return int(status), raw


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
