"""Owner-operated Anthropic relay preparation. No server or application entry point."""

import argparse
import getpass
import hmac
import http.client
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import warnings
from contextlib import closing
from ctypes import CDLL, POINTER, Structure, byref, c_char_p, c_int32, c_long, c_uint32, c_void_p
from pathlib import Path
from secrets import token_hex
from stat import S_IMODE, S_ISREG, S_IWGRP, S_IWOTH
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

# This checkpoint cannot dispatch, even with a provisioned Keychain item.
LIVE_DISPATCH_ENABLED = False
CAP_NANO_USD = 5_000_000_000
SMOKE_NANO_USD = 10_000_000
# Ceiling rates in nano-USD/token, pending verification against the owner's plan.
INPUT_RATE = 5_000
OUTPUT_RATE = 25_000
ACCOUNT = "eka-dev-inference"
SERVICE = "com.eka.EKA-Dev.eka-dev-haiku"
SECURITY = "/usr/bin/security"
TIMEOUT = 30
_SLOT = "synthetic-messages-v1"


class Denied(RuntimeError):
    pass


def _host_only():
    if sys.platform != "darwin" or os.geteuid() == 0 or os.environ.get("SANDBOX_NAME"):
        raise Denied("Run this command directly on the owner's Mac as a standard user")


class _Attribute(Structure):
    _fields_ = [("tag", c_uint32), ("length", c_uint32), ("data", c_char_p)]


class _Attributes(Structure):
    _fields_ = [("count", c_uint32), ("attributes", POINTER(_Attribute))]


def _fourcc(name):
    return int.from_bytes(name, "big")


def _create_keychain_item(path, service, value):
    """Write using the native API with an explicit empty trusted-application list."""
    try:
        cf = CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        security = CDLL("/System/Library/Frameworks/Security.framework/Security")
        cf.CFArrayCreate.argtypes = [c_void_p, c_void_p, c_long, c_void_p]
        cf.CFArrayCreate.restype = c_void_p
        cf.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
        cf.CFStringCreateWithCString.restype = c_void_p
        cf.CFRelease.argtypes = [c_void_p]
        cf.CFRelease.restype = None
        security.SecKeychainOpen.argtypes = [c_char_p, POINTER(c_void_p)]
        security.SecKeychainOpen.restype = c_int32
        security.SecAccessCreate.argtypes = [c_void_p, c_void_p, POINTER(c_void_p)]
        security.SecAccessCreate.restype = c_int32
        create = security.SecKeychainItemCreateFromContent
        create.argtypes = [
            c_uint32,
            POINTER(_Attributes),
            c_uint32,
            c_char_p,
            c_void_p,
            c_void_p,
            POINTER(c_void_p),
        ]
        create.restype = c_int32
    except AttributeError, OSError:
        raise Denied("Native Keychain installation is unavailable") from None

    keychain, access, item = c_void_p(), c_void_p(), c_void_p()
    trusted = cf.CFArrayCreate(None, None, 0, None)
    label = cf.CFStringCreateWithCString(None, service.encode("ascii"), 0x08000100)
    fields = ((b"acct", ACCOUNT.encode("ascii")), (b"svce", service.encode("ascii")))
    attributes = (_Attribute * len(fields))(
        *(_Attribute(_fourcc(tag), len(data), data) for tag, data in fields)
    )
    values = _Attributes(len(fields), attributes)
    try:
        if (
            not trusted
            or not label
            or security.SecKeychainOpen(os.fsencode(path), byref(keychain))
            or security.SecAccessCreate(label, trusted, byref(access))
            or create(
                _fourcc(b"genp"), byref(values), len(value), value, keychain, access, byref(item)
            )
        ):
            raise Denied("Native Keychain installation was denied")
    finally:
        for reference in (item, access, keychain, label, trusted):
            if reference:
                cf.CFRelease(reference)


class Keychain:
    """Login Keychain items with no preauthorized application ACL."""

    def __init__(self):
        _host_only()
        self.path = Path.home() / "Library/Keychains/login.keychain-db"
        details = self.path.lstat()
        # macOS protects item access independently of the encrypted database's
        # read bits. Other users must still be unable to write the file.
        if (
            not S_ISREG(details.st_mode)
            or details.st_uid != os.geteuid()
            or details.st_mode & (S_IWGRP | S_IWOTH)
            or self.path.resolve() != self.path
        ):
            raise Denied("The expected owner-controlled Mac login Keychain is unavailable")

    def _item(self, service):
        return ["-a", ACCOUNT, "-s", service, str(self.path)]

    def _run(self, args, *, capture=False):
        try:
            return subprocess.run(
                [SECURITY, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=TIMEOUT,
                env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
            )
        except OSError, subprocess.TimeoutExpired:
            raise Denied("Keychain operation unavailable") from None

    def exists(self, service):
        result = self._run(["find-generic-password", *self._item(service)])
        if result.returncode not in (0, 44):
            raise Denied("Cannot verify the Keychain item")
        return result.returncode == 0

    def add(self, service, value):
        if self.exists(service):
            raise Denied("Keychain item already exists")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{16,256}", value):
            raise Denied("Invalid credential format")
        _create_keychain_item(self.path, service, value.encode("ascii"))
        if not self.exists(service):
            raise Denied("Keychain installation was not verified")

    def read(self, service):
        result = self._run(["find-generic-password", "-w", *self._item(service)], capture=True)
        if result.returncode or not re.fullmatch(rb"[a-zA-Z0-9_-]{16,256}\n?", result.stdout):
            raise Denied("Keychain access was denied")
        return result.stdout.strip().decode("ascii")

    def delete(self, service):
        result = self._run(["delete-generic-password", *self._item(service)])
        if result.returncode or self.exists(service):
            raise Denied("Canary cleanup failed")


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
        bound = SYNTHETIC_INPUT_LIMIT * INPUT_RATE + SYNTHETIC_OUTPUT_TOKENS * OUTPUT_RATE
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
        cost = input_tokens * INPUT_RATE + output_tokens * OUTPUT_RATE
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

    def __init__(self, ledger, read_secret, exchange):
        self._ledger = ledger
        self._read_secret = read_secret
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
        status, raw = self._exchange(self._read_secret(), body)
        if status != 200 or type(raw) is not bytes or len(raw) > MAX_RESPONSE_BYTES:
            raise Denied("Anthropic response unavailable; reservation retained")
        envelope = json_object(raw)
        self._ledger.settle(envelope)
        if response_object(envelope) != {"color": "blue"}:
            raise Denied("Anthropic response failed the synthetic schema")
        return {"result": "verified"}


def _deadline(*_):
    raise TimeoutError


def _post(secret, body):
    if not LIVE_DISPATCH_ENABLED:
        raise Denied("External dispatch is disabled")
    _host_only()
    # Direct verified TLS to the pinned endpoint. No redirects, proxy, SDK or retry.
    connection = http.client.HTTPSConnection(HOST, timeout=TIMEOUT)
    previous = signal.signal(signal.SIGALRM, _deadline)
    signal.setitimer(signal.ITIMER_REAL, TIMEOUT)
    try:
        connection.request(
            "POST",
            PATH,
            body,
            {
                "x-api-key": secret,
                "anthropic-version": API_VERSION,
                "content-type": "application/json",
            },
        )
        response = connection.getresponse()
        return response.status, response.read(MAX_RESPONSE_BYTES + 1)
    except OSError, http.client.HTTPException:
        raise Denied("Anthropic response unavailable; reservation retained") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("plan", "initialize", "canary", "install", "status", "smoke")
    )
    command = parser.parse_args().command
    if command == "plan":
        print(
            json.dumps(
                {
                    "dispatch_enabled": LIVE_DISPATCH_ENABLED,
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
    if command == "smoke" and not LIVE_DISPATCH_ENABLED:
        raise Denied("External dispatch is disabled")
    _host_only()
    os.umask(0o077)
    ledger = Ledger(Path.home() / "Library/Application Support/EKA Anthropic Relay/usage.sqlite")
    if command == "initialize":
        ledger.create()
        print("Initialized the private Anthropic ledger")
    elif command == "status":
        print(json.dumps({**ledger.status(), "dispatch_enabled": LIVE_DISPATCH_ENABLED}))
    elif command == "canary":
        keychain = Keychain()
        service = SERVICE + ".canary." + token_hex(8)
        canary = token_hex(24)
        keychain.add(service, canary)
        try:
            if not hmac.compare_digest(canary, keychain.read(service)):
                raise Denied("Keychain canary did not match")
        finally:
            keychain.delete(service)
        print("Synthetic Keychain canary round trip and cleanup verified")
    elif command == "install":
        keychain = Keychain()
        if keychain.exists(SERVICE):
            raise Denied("Keychain item already exists")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                value = getpass.getpass("EKA Anthropic key (masked): ")
            except getpass.GetPassWarning, EOFError:
                raise Denied("An owner-controlled terminal is required") from None
        keychain.add(SERVICE, value)
        print("Verified presence of the restricted Keychain item")
    else:
        keychain = Keychain()
        relay = Relay(ledger, lambda: keychain.read(SERVICE), _post)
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
