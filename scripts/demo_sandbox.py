"""Manage only the Quick Start backend in the existing Linux sandbox."""

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic, sleep

PORT = 8000
ROOT = Path(__file__).resolve().parents[1]


def process_start(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] != "Z":
            return fields[19]
    except FileNotFoundError:
        pass
    return None


@contextmanager
def managed_process(record):
    if record is None or record["started"] is None:
        yield None
        return
    pid = record["pid"]
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        yield None
        return
    try:
        running = process_start(pid) == record["started"]
        yield fd if running else None
    finally:
        os.close(fd)


def stop(record, state):
    with managed_process(record) as fd:
        if fd is not None:
            try:
                signal.pidfd_send_signal(fd, signal.SIGTERM)
            except ProcessLookupError:
                pass
            deadline = monotonic() + 10
            while process_start(record["pid"]) == record["started"]:
                if monotonic() >= deadline:
                    raise RuntimeError(
                        "The EKA demo is still shutting down. Run stop-demo.sh again."
                    )
                sleep(0.2)
    state.unlink(missing_ok=True)


def ready():
    for endpoint, expected in [("/healthz", "alive"), ("/readyz", "ready")]:
        connection = HTTPConnection("127.0.0.1", PORT, timeout=1)
        try:
            connection.request("GET", endpoint)
            response = connection.getresponse()
            if response.status != 200 or json.loads(response.read(256)) != {"status": expected}:
                return False
        except OSError, HTTPException, ValueError:
            return False
        finally:
            connection.close()
    return True


def forward_peer():
    route = subprocess.run(
        ["ip", "-j", "-4", "route", "show", "default", "dev", "eth0"],
        check=True,
        capture_output=True,
        text=True,
    )
    gateways = {entry["gateway"] for entry in json.loads(route.stdout) if "gateway" in entry}
    if len(gateways) != 1:
        raise RuntimeError("Could not identify the sandbox's IPv4 forwarding peer on eth0.")
    (peer,) = gateways
    return peer


def start(record, state, database, development):
    with managed_process(record) as fd:
        if fd is not None:
            if not ready():
                raise RuntimeError(
                    "EKA is running but unready. Check the demo log or run stop-demo.sh."
                )
            return record["token"]

    with socket.socket() as port:
        port.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            port.bind(("0.0.0.0", PORT))
        except OSError:
            raise RuntimeError("Sandbox port 8000 is in use by an unmanaged process.") from None
    if not database.is_file():
        raise RuntimeError("The completed hosted index is missing from its existing sandbox path.")
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("The existing Gemini credential is unavailable in this sandbox.")

    token = secrets.token_urlsafe(32)
    with state.with_suffix(".log").open("ab") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "src.eka.demo",
                "serve",
                "--host",
                "0.0.0.0",
                "--port",
                str(PORT),
                "--forward-peer",
                forward_peer(),
            ],
            cwd=ROOT,
            env={
                **os.environ,
                "EKA_DATABASE": str(database),
                "EKA_DEVELOPMENT_STATE": str(development),
                "EKA_MODE": "demo",
                "EKA_PROVIDER": "gemini-development",
                "EKA_DEMO_PRINCIPAL": "aster-operator",
                "EKA_DEMO_TOKEN": token,
            },
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )

    record = {"pid": server.pid, "started": process_start(server.pid), "token": token}
    staged = state.with_suffix(".tmp")
    try:
        staged.write_text(json.dumps(record), encoding="utf-8")
        staged.replace(state)
        deadline = monotonic() + 25
        while server.poll() is None and monotonic() < deadline:
            if ready():
                return token
            sleep(0.25)
        raise RuntimeError(f"EKA did not become ready. See {state.with_suffix('.log')}.")
    except BaseException:
        if server.poll() is None:
            stop(record, state)
        else:
            state.unlink(missing_ok=True)
        raise
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop"])
    args = parser.parse_args()
    os.umask(0o077)
    data = Path.home() / ".local" / "share" / "eka"
    runtime = data / "quick-start"
    try:
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        if runtime.stat().st_uid != os.getuid() or runtime.stat().st_mode & 0o077:
            raise RuntimeError("The EKA Quick Start directory must be owner-only.")
        state = runtime / "demo.json"
        with (runtime / "demo.lock").open("a") as lock:
            flock(lock, LOCK_EX)
            record = json.loads(state.read_text()) if state.exists() else None
            if args.action == "stop":
                stop(record, state)
            else:
                print(
                    start(
                        record,
                        state,
                        data / "eka23-campaign-r1" / "index.db",
                        data / "eka23-development",
                    )
                )
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"EKA Quick Start: {exc}\n")


if __name__ == "__main__":
    main()
