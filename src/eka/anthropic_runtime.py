"""Native Anthropic connectivity and durable EKA accounting."""

import os
import sqlite3
import subprocess
from contextlib import closing
from stat import S_IMODE
from time import monotonic, time
from uuid import uuid4

from .anthropic_messages import (
    API_VERSION,
    HOST,
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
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
from .gemini_http import _curl_value, _sandbox_proxy

CAP_NANO_USD = 5_000_000_000
SMOKE_NANO_USD = 10_000_000
INPUT_RATE = 100
OUTPUT_RATE = 500
LONG_PROMPT_TOKENS = 100_000
LONG_INPUT_RATE = 500
LONG_OUTPUT_RATE = 2_500
TIMEOUT = 30
LIVE_HOLD = 10_000_000
LIVE_INPUT_LIMIT = 20_000
LIVE_OUTPUT_LIMIT = MAX_OUTPUT_TOKENS
_LIVE_PREFIX = "p2-c:"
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

    def live_remaining(self, max_attempts):
        with closing(self._connect()) as db:
            _, accounted, _, halted = self._totals(db)
            attempts = db.execute(
                "SELECT count(*) FROM attempts WHERE slot GLOB 'p2-c:*'"
            ).fetchone()[0]
        return (
            0
            if halted
            else max(0, min(max_attempts - attempts, (CAP_NANO_USD - accounted) // LIVE_HOLD))
        )

    def reserve_live(self, max_attempts):
        slot = _LIVE_PREFIX + uuid4().hex
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _, accounted, _, halted = self._totals(db)
            attempts = db.execute(
                "SELECT count(*) FROM attempts WHERE slot GLOB 'p2-c:*'"
            ).fetchone()[0]
            bound = LIVE_INPUT_LIMIT * INPUT_RATE + LIVE_OUTPUT_LIMIT * OUTPUT_RATE
            if (
                halted
                or bound > LIVE_HOLD
                or attempts >= max_attempts
                or accounted + LIVE_HOLD > CAP_NANO_USD
            ):
                raise Denied("Anthropic allowance is exhausted")
            db.execute(
                "INSERT INTO attempts VALUES (?, ?, ?, NULL, NULL, NULL, 'held')",
                (slot, int(time()), LIVE_HOLD),
            )
        return slot

    def settle(self, envelope, *, slot=_SLOT, output_limit=SYNTHETIC_OUTPUT_TOKENS):
        input_tokens, output_tokens = response_usage(envelope)
        rates = (
            (LONG_INPUT_RATE, LONG_OUTPUT_RATE)
            if input_tokens > LONG_PROMPT_TOKENS
            else (INPUT_RATE, OUTPUT_RATE)
        )
        cost = input_tokens * rates[0] + output_tokens * rates[1]
        live = slot.startswith(_LIVE_PREFIX)
        exceeded = (
            input_tokens > (LIVE_INPUT_LIMIT if live else SYNTHETIC_INPUT_LIMIT)
            or output_tokens > output_limit
            or cost > (LIVE_HOLD if live else SMOKE_NANO_USD)
        )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._totals(db)
            if not db.execute(
                "UPDATE attempts SET settled=?, input_tokens=?, output_tokens=?, outcome=?"
                " WHERE slot=? AND outcome='held'",
                (cost, input_tokens, output_tokens, "halted" if exceeded else "settled", slot),
            ).rowcount:
                raise Denied("Anthropic reservation is unavailable")
        if exceeded:
            raise Denied("Anthropic usage exceeded the approved bound")
        return input_tokens, output_tokens, cost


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
    return _native_request(path, body, TIMEOUT)


def post_live(body, deadline):
    remaining = min(TIMEOUT, deadline - monotonic())
    if remaining <= 0:
        raise TimeoutError("Anthropic deadline exceeded")
    _sandbox_only()
    if type(body) is not bytes or len(body) > MAX_REQUEST_BYTES:
        raise Denied("Anthropic request outside the byte limit")
    wire = json_object(body)
    if (
        wire.get("model") != MODEL
        or wire.get("service_tier") != "standard_only"
        or wire.get("inference_geo") != "global"
        or wire.get("thinking") != {"type": "disabled"}
        or type(wire.get("max_tokens")) is not int
        or not 1 <= wire["max_tokens"] <= LIVE_OUTPUT_LIMIT
        or wire.keys()
        != {
            "model",
            "max_tokens",
            "system",
            "messages",
            "output_config",
            "service_tier",
            "inference_geo",
            "thinking",
        }
    ):
        raise Denied("Anthropic request outside the live allowlist")
    return _native_request(PATH, body, remaining)


def _native_request(path, body, duration):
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
                f"{duration:.3f}",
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
            timeout=duration + 1,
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
