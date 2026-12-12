"""Manage the local or sandbox Quick Start backend."""

import argparse
import errno
import json
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic, sleep

from src.eka.demo_session import sandbox_forward_peer
from src.eka.egress import CampaignFailure
from src.eka.embeddings import OfflineEmbedding
from src.eka.ingest import digest
from src.eka.portfolio_demo import prepare_portfolio
from src.eka.portfolio_hosted import PortfolioRuntime
from src.eka.portfolio_scale import _read_review, build_release
from src.eka.retrieval import IndexUnavailable, VectorStore
from src.eka.sample_demo import GENERATION_MODELS, SampleRuntime, sample_profile

DEFAULT_PORT = 8000
ROOT = Path(__file__).resolve().parents[1]
EXPANDED = ROOT / "data/portfolio-scale/expanded"
HOSTED_SETTINGS = {
    "GEMINI_API_KEY",
    "EKA_EMBEDDING_MODEL",
    "EKA_EMBEDDING_DIMENSIONS",
    "EKA_GENERATION_MODEL",
    "EKA_DAILY_ATTEMPTS",
}


def process_start(pid):
    if sys.platform != "linux":
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart=", "-o", "stat="],
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
            capture_output=True,
            text=True,
        )
        fields = result.stdout.strip().rsplit(maxsplit=1)
        return (
            fields[0]
            if result.returncode == 0 and len(fields) == 2 and "Z" not in fields[1]
            else None
        )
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
    if sys.platform != "linux":
        yield pid if process_start(pid) == record["started"] else None
        return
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
                if sys.platform == "linux":
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                else:
                    os.kill(fd, signal.SIGTERM)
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


def ready(port):
    for endpoint, expected in [("/healthz", "alive"), ("/readyz", "ready")]:
        connection = HTTPConnection("127.0.0.1", port, timeout=1)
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


def load_settings():
    settings = ROOT / ".env"
    if not settings.is_file():
        return
    for number, raw in enumerate(settings.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.removeprefix("export ").partition("=")
        if not separator:
            raise ValueError(f"Expected NAME=value on .env line {number}")
        name = name.strip()
        if name in HOSTED_SETTINGS:
            value = value.strip()
            if value[:1] in ("'", '"') and value[-1:] == value[:1]:
                value = value[1:-1]
            os.environ.setdefault(name, value)


def local_config(mode, state):
    if mode == "scale":
        review = EXPANDED / "review.json"
        release = state / f"scale-{digest(_read_review(review))[:20]}"
        return {
            "EKA_PROVIDER": "offline",
            "EKA_DATABASE": str(release / "index.db"),
            "EKA_PORTFOLIO_DEMO": "1",
            "EKA_PORTFOLIO_RELEASE": str(release),
        }
    if mode == "offline":
        return {
            "EKA_PROVIDER": "offline",
            "EKA_DATABASE": str(state / "portfolio-v1.db"),
            "EKA_PORTFOLIO_DEMO": "1",
        }
    load_settings()
    profile = sample_profile()
    return {
        "EKA_PROVIDER": "gemini-sample",
        "EKA_DATABASE": str(state / f"{profile.name}-{profile.dimension}.db"),
        "EKA_DEVELOPMENT_STATE": str(state / "usage"),
    }


def prepare(database, provider):
    if provider == "gemini-sample":
        SampleRuntime.from_env().prepare(database)
    elif provider == "gemini-portfolio":
        if not database.is_file():
            raise RuntimeError("The approved customer Gemini index is missing.")
        runtime = PortfolioRuntime.from_env()
        with VectorStore(database, read_only=True) as store:
            runtime.campaign.verify_index(store, runtime.embedding)
    elif provider == "offline":
        with VectorStore(database) as store:
            generation = store.publish(
                ROOT / "data" / "synthetic" / "ag-100", expected_generation=store.generation
            )
            embedding = OfflineEmbedding()
            try:
                store.current_build(embedding)
            except IndexUnavailable:
                store.build_index(embedding, expected_generation=generation)
    elif not database.is_file():
        raise RuntimeError("The existing sandbox hosted index is missing.")
    elif not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("The existing Gemini credential is unavailable in the sandbox.")


def reserve_listener(host, port):
    for candidate in (DEFAULT_PORT, 0) if port is None else (port,):
        listener = socket.socket()
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((host, candidate))
            listener.listen()
            return listener
        except OSError as exc:
            listener.close()
            if exc.errno != errno.EADDRINUSE:
                raise
    raise RuntimeError(f"Port {port} is in use. Stop its listener or choose another --port.")


def start(record, state, config, port, mode):
    model = os.getenv("EKA_GENERATION_MODEL", GENERATION_MODELS[0]) if mode == "hosted" else None
    scoped_sandbox = mode in {"sandbox", "sandbox-portfolio"}
    with managed_process(record) as fd:
        if fd is not None:
            active_port = record.get("setup", [None, DEFAULT_PORT])[1]
            if record.get("setup") != [
                mode,
                active_port,
                config["EKA_DATABASE"],
                model,
            ] or port not in (None, active_port):
                raise RuntimeError(
                    "EKA is already running with other settings. Run stop-demo.sh first."
                )
            if not record.get("browser_sessions"):
                stop(record, state)
            elif not ready(active_port):
                raise RuntimeError(
                    "EKA is running but unready. Check the demo log or run stop-demo.sh."
                )
            else:
                return active_port

    host = "0.0.0.0" if scoped_sandbox else "127.0.0.1"
    with reserve_listener(host, port) as listener:
        port = listener.getsockname()[1]
        os.environ.update(config)
        database = Path(config["EKA_DATABASE"])
        portfolio = config.get("EKA_PORTFOLIO_DEMO") == "1"
        if mode == "scale":
            release = Path(config["EKA_PORTFOLIO_RELEASE"])
            if not release.exists():
                build_release(EXPANDED / "review.json", EXPANDED, release)
        elif portfolio:
            prepare_portfolio(database)
        else:
            prepare(database, config["EKA_PROVIDER"])

        token = secrets.token_urlsafe(32)
        environment = {
            **os.environ,
            "EKA_MODE": "demo",
            "EKA_DEMO_PRINCIPAL": "aster-operator",
            "EKA_DEMO_TOKEN": token,
            "EKA_BROWSER_SESSIONS": "1",
            "EKA_PORTFOLIO_DEMO": "1" if portfolio else "0",
        }
        if mode in {"offline", "scale"}:
            environment.pop("GEMINI_API_KEY", None)
        if mode != "scale":
            environment.pop("EKA_PORTFOLIO_RELEASE", None)
        fd = listener.fileno()
        command = [
            sys.executable,
            "-m",
            "src.eka.demo",
            "serve",
            "--host",
            host,
            "--port",
            str(port),
            "--listener-fd",
            str(fd),
        ]
        if scoped_sandbox:
            command += ["--forward-peer", sandbox_forward_peer()]
        with state.with_suffix(".log").open("ab") as log:
            server = subprocess.Popen(
                command,
                cwd=ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
                pass_fds=(fd,),
            )

    record = {
        "pid": server.pid,
        "started": process_start(server.pid),
        "token": token,
        "setup": [mode, port, config["EKA_DATABASE"], model],
        "browser_sessions": True,
    }
    staged = state.with_suffix(".tmp")
    try:
        staged.write_text(json.dumps(record), encoding="utf-8")
        staged.replace(state)
        deadline = monotonic() + 25
        while server.poll() is None and monotonic() < deadline:
            if ready(port):
                return port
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
    parser.add_argument(
        "--mode",
        choices=["sandbox", "sandbox-portfolio", "offline", "scale", "hosted"],
        default="sandbox",
    )
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    scoped_sandbox = args.mode in {"sandbox", "sandbox-portfolio"}
    if scoped_sandbox and args.port is None:
        args.port = DEFAULT_PORT
    if args.port is not None and (
        not 1024 <= args.port <= 65535 or (scoped_sandbox and args.port != DEFAULT_PORT)
    ):
        parser.error("Choose a local port from 1024 through 65535 or use sandbox port 8000")
    os.umask(0o077)
    data = Path.home() / ".local" / "share" / "eka"
    runtime = data / "quick-start" if scoped_sandbox else ROOT / "var" / "quick-start"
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
                if scoped_sandbox:
                    ledger = data / "eka23-development"
                    customer = args.mode == "sandbox-portfolio"
                    database = (
                        ledger / "portfolio-customer-v1.db"
                        if customer
                        else data / "eka23-campaign-r1" / "index.db"
                    )
                    config = {
                        "EKA_PROVIDER": "gemini-portfolio" if customer else "gemini-development",
                        "EKA_DATABASE": str(database),
                        "EKA_DEVELOPMENT_STATE": str(ledger),
                    }
                else:
                    config = local_config(args.mode, runtime)
                print(start(record, state, config, args.port, args.mode))
    except CampaignFailure as exc:
        parser.exit(1, f"EKA Quick Start: Gemini sample setup stopped ({exc.reason}).\n")
    except sqlite3.Error:
        parser.exit(1, "EKA Quick Start: could not open the local demo database.\n")
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"EKA Quick Start: {exc}\n")


if __name__ == "__main__":
    main()
