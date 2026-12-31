"""Fence and register exact Vertex runtimes under the capacity authority in EAEP 8166699934."""

import argparse
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from pathlib import Path
from stat import S_IMODE
from time import time

from scripts import prepare_vertex_owner_activation as prepare
from src.eka.framework_gemini import FULLY_RETAINED_UNKNOWN, runtime_sha256
from src.eka.framework_vertex import (
    FUNCTIONAL_QA_CONTINUATION,
    FUNCTIONAL_QA_INCREMENT,
    FUNCTIONAL_QA_REFERENCE,
    FUNCTIONAL_QA_SECONDS,
    WIX_RETEST_FIRST_SLICE,
    WIX_RETEST_QUESTION,
    VertexScope,
    credential_handle,
    functional_qa_headroom,
)
from src.eka.ingest import digest

PRIOR_ENGINEERING_START = 1_797_726_734  # 2026-12-20 00:32:14 UTC
PRIOR_ENGINEERING_END = PRIOR_ENGINEERING_START + 8 * 3600
F1_F5_SLICE = 7
CAPACITY_SLICE = 9
AUTHORITY_REVISION = "eaep-issue-1-8166699934"
CAPACITY_ACCOUNTING_FLOOR = (37, 82, 321_594_150)
CAMPAIGN_QUERY_CAP = 47
WIX_RETEST_QUERY_CAP = 50  # EAEP Issue #1, comment 8168001192
WIX_RETEST_ACCOUNTING_FLOOR = (47, 108, 354_602_450)
CAMPAIGN_START_CAP = 118
ORIGINAL = Path("/tmp/eka-vertex-owner.LpFI0Geu")
ORIGINAL_SCOPE = "ca57e8f57e88acc212bde25b8d63d84fa0fe2658773a9f5510bd8ef52e147a63"
ORIGINAL_ADMISSION = "4fa7256e7052b2642f5f340e97942dbce4e6d93bf619fcdcc82113c73b4b48e7"
PROVENANCE = "f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27"
INDEXES = Path(
    "/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant"
    "/var/corrective-vertex-7832543330"
)
TABLE = """
CREATE TABLE IF NOT EXISTS framework_functional_continuation (
    sequence INTEGER PRIMARY KEY CHECK (sequence > 0),
    reference TEXT NOT NULL UNIQUE REFERENCES framework_paid_lease(reference),
    session TEXT NOT NULL,
    scope_sha256 TEXT NOT NULL UNIQUE,
    executable TEXT NOT NULL,
    runtime_sha256 TEXT NOT NULL,
    starts_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    prior_queries INTEGER NOT NULL,
    prior_starts INTEGER NOT NULL,
    prior_spend INTEGER NOT NULL,
    CHECK (expires_at - starts_at = 14400)
)
"""


def private(path, mode):
    if path.resolve(strict=True) != path:
        raise ValueError("Noncanonical continuation path")
    info = path.stat()
    if info.st_uid != os.geteuid() or S_IMODE(info.st_mode) != mode:
        raise ValueError("Continuation state must remain owner-only")
    return path


def private_session(path):
    if not re.fullmatch(r"/tmp/eka-vertex-owner\.[A-Za-z0-9]{8}", str(path)):
        raise ValueError("Use the private engineering session")
    return private(path, 0o700)


def active_or_closed(path, name):
    live = path / name
    closed = path / (name + ".closed")
    if live.exists() == closed.exists():
        raise ValueError("Expected exactly one live or fenced path")
    return live if live.exists() else closed


def fence(path):
    path = private(path, 0o700)
    scope = private(active_or_closed(path, "scope.json"), 0o600)
    admission = private(active_or_closed(path, "admission"), 0o700)
    if (path / "worker").exists() or (path / "access").exists() or (path / "ui.sock").exists():
        raise ValueError("Stop the guest worker before fencing its scope")
    lock = admission / "worker.lock"
    descriptor = os.open(lock, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as worker:
        private(lock, 0o600)
        flock(worker, LOCK_EX | LOCK_NB)
        if admission.name == "admission":
            admission.rename(path / "admission.closed")
        if scope.name == "scope.json":
            scope.rename(path / "scope.json.closed")


def closed_grant(db, root, reference, expected_sha):
    root = private(root, 0o700)
    if (root / "admission").exists() or (root / "scope.json").exists():
        raise ValueError("The previous scope is still open")
    raw = private(root / "scope.json.closed", 0o600).read_bytes()
    if sha256(raw).hexdigest() != expected_sha or db.execute(
        "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?", (reference,)
    ).fetchone() != (expected_sha,):
        raise ValueError("The archived grant and paid ledger do not match")
    scope = VertexScope.model_validate_json(raw)
    if scope.reference != reference or Path(scope.local_state) != root / "admission":
        raise ValueError("Unexpected archived scope identity")
    if scope.product_recovery:
        if any(os.path.lexists(root / name) for name in ("worker", "access", "ui.sock")):
            raise ValueError("Product recovery requires an inactive fenced worker")
        lock = private(root / "admission.closed" / "worker.lock", 0o600)
        with lock.open("rb") as worker:
            flock(worker, LOCK_EX | LOCK_NB)
    ledger = private(root / "admission.closed" / "development-usage.sqlite3", 0o600)
    if (
        reference == FUNCTIONAL_QA_REFERENCE
        and sha256(ledger.read_bytes()).hexdigest() != ORIGINAL_ADMISSION
    ):
        raise ValueError("The original admission evidence differs from its closeout")
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as local:
        if local.execute(
            "SELECT scope_sha256,starts,expires FROM framework_live_lease"
        ).fetchone() != (expected_sha, scope.starts_at, scope.expires_at):
            raise ValueError("The archived admission identity differs from its paid grant")
        queries, pending = local.execute(
            "SELECT count(*),count(CASE WHEN status IS NULL THEN 1 END) FROM framework_query"
        ).fetchone()
        local_starts = set(
            local.execute(
                "SELECT attempt,request_id,stage,digest FROM framework_attempt WHERE started=1"
            )
        )
    links = db.execute(
        f"""SELECT l.local_attempt,l.request_id,l.stage,l.digest,l.launch_state,s.reported_input,s.accounted,
                   coalesce(({FULLY_RETAINED_UNKNOWN}),0),
                   coalesce(s.reserved > 0 AND s.reserved =
                       s.input_limit * r.input_rate + s.output_limit * r.output_rate, 0)
            FROM framework_paid_grounded_link l LEFT JOIN development_spend s USING(attempt_id)
            LEFT JOIN development_attempt a ON a.id=l.attempt_id
            LEFT JOIN development_spend_rates r ON r.attempt_id=l.attempt_id WHERE l.reference=?""",
        (reference,),
    ).fetchall()
    starts = {row[:4] for row in links if row[4] == "started"}
    if (
        pending
        or starts != local_starts
        or any(
            (
                row[4] == "started"
                and (
                    row[6] is None
                    or (
                        row[5] is None
                        and not (
                            row[7]
                            and (
                                scope.retains_completed_unknown
                                or (scope.product_recovery and row[8])
                            )
                        )
                    )
                )
            )
            or (row[4] != "started" and (row[4] != "no_start" or row[6] != 0))
            for row in links
        )
    ):
        raise ValueError("The previous grant has unresolved queries, reservations or usage")
    accounted = sum(row[6] for row in links)
    if scope.product_recovery and (
        (scope.max_queries is not None and queries > scope.max_queries)
        or len(starts) > scope.max_wire_starts
        or accounted > scope.incremental_nano_usd
    ):
        raise ValueError("The previous product recovery grant exceeds its own ceilings")
    return scope, queries, len(starts), accounted


AUTHORITY_TABLE = """
CREATE TABLE IF NOT EXISTS framework_functional_authority (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    revision TEXT NOT NULL,
    session TEXT NOT NULL,
    revoked INTEGER NOT NULL CHECK (revoked IN (0, 1))
)
"""


def authority(db, session, *, required=False):
    row = None
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='framework_functional_authority'"
    ).fetchone():
        row = db.execute(
            "SELECT revision,session,revoked FROM framework_functional_authority WHERE singleton=1"
        ).fetchone()
    if row is None and not required:
        return
    if row != (AUTHORITY_REVISION, str(session), 0):
        raise ValueError("Capacity authority is missing, revoked or belongs to another session")


def activation_window(step, previous_runtime, now):
    if step < CAPACITY_SLICE or previous_runtime is None or now < previous_runtime[0]:
        raise ValueError("The prior runtime history must be reconciled before activation")
    return now, now + FUNCTIONAL_QA_SECONDS


def revoke(session):
    shared = private(
        Path.home() / ".local/share/eka/eka23-development/development-usage.sqlite3", 0o600
    )
    with (
        shared.open("rb") as lock,
        closing(sqlite3.connect(shared.as_uri() + "?mode=rw", uri=True)) as db,
        db,
    ):
        flock(lock, LOCK_EX | LOCK_NB)
        db.execute("BEGIN IMMEDIATE")
        latest = db.execute(
            "SELECT sequence,session FROM framework_functional_continuation ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        if latest is None or latest[1] != str(session):
            raise ValueError("Revocation requires the exact campaign session")
        root = session / f"grant-{latest[0]}"
        if (
            any(
                (session / name).exists()
                for name in ("active-grant", "worker", "access", "ui.sock")
            )
            or not (root / "scope.json.closed").is_file()
            or not (root / "admission.closed").is_dir()
            or (root / "scope.json").exists()
            or (root / "admission").exists()
        ):
            raise ValueError("Stop and fence the active grant before recording revocation")
        authority(db, session, required=latest[0] >= CAPACITY_SLICE)
        db.execute(AUTHORITY_TABLE)
        db.execute(
            """INSERT INTO framework_functional_authority VALUES (1, ?, ?, 1)
               ON CONFLICT(singleton) DO UPDATE SET revoked=1""",
            (AUTHORITY_REVISION, str(session)),
        )
    print(f"Revoked {AUTHORITY_REVISION}; archived scopes and accounting retained", flush=True)


def chain(db, session):
    original, queries, starts, accounted = closed_grant(
        db, ORIGINAL, FUNCTIONAL_QA_REFERENCE, ORIGINAL_SCOPE
    )
    if (queries, starts, accounted) != (7, 12, 15_684_300):
        raise ValueError("The published original campaign totals have changed")
    rows = []
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='framework_functional_continuation'"
    ).fetchone():
        rows = db.execute(
            """SELECT sequence,reference,session,scope_sha256,starts_at,expires_at,
                      prior_queries,prior_starts,prior_spend
               FROM framework_functional_continuation ORDER BY sequence"""
        ).fetchall()
    fixed = None
    for sequence, record in enumerate(rows, 1):
        number, ref, stored_session, scope_hash, begin, end, q, calls, usd = record
        if number in (3, F1_F5_SLICE):
            fixed = None
        if number == 3 and not PRIOR_ENGINEERING_START <= begin < end <= PRIOR_ENGINEERING_END:
            raise ValueError("The historical live window exceeds its engineering authority")
        if number == F1_F5_SLICE and (
            begin < PRIOR_ENGINEERING_END or end - begin != FUNCTIONAL_QA_SECONDS
        ):
            raise ValueError(
                "The F1–F5 live window overlaps a prior authority or has an invalid duration"
            )
        if number >= CAPACITY_SLICE:
            # Every capacity grant has its own finite runtime lease. The closed-grant
            # check below still requires the prior worker to be fenced and reconciled.
            fixed = activation_window(number, fixed, begin)
        if (
            number != sequence
            or stored_session != str(session)
            or ref != f"{FUNCTIONAL_QA_CONTINUATION}-{number}"
            or (q, calls, usd) != (queries, starts, accounted)
            or (fixed is not None and (begin, end) != fixed)
        ):
            raise ValueError("The continuation chain or fixed expiry differs")
        prior, used_queries, used_starts, cost = closed_grant(
            db, session / f"grant-{number}", ref, scope_hash
        )
        if (prior.starts_at, prior.expires_at) != (begin, end):
            raise ValueError("The original continuation expiry changed")
        fixed = begin, end
        queries += used_queries
        starts += used_starts
        accounted += cost
    step = len(rows) + 1
    authority(db, session, required=step > CAPACITY_SLICE)
    if step >= CAPACITY_SLICE and any(
        actual < floor
        for actual, floor in zip(
            (queries, starts, accounted), CAPACITY_ACCOUNTING_FLOOR, strict=True
        )
    ):
        raise ValueError("The reconciled campaign totals are below the published capacity baseline")
    headroom = min(
        FUNCTIONAL_QA_INCREMENT - accounted,
        functional_qa_headroom(db),
        original.cumulative_nano_usd
        - db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0],
    )
    query_cap = CAMPAIGN_QUERY_CAP
    if step >= WIX_RETEST_FIRST_SLICE:
        if any(
            actual < floor
            for actual, floor in zip(
                (queries, starts, accounted), WIX_RETEST_ACCOUNTING_FLOOR, strict=True
            )
        ):
            raise ValueError("Campaign totals are below the targeted Wix amendment baseline")
        query_cap = WIX_RETEST_QUERY_CAP
    # Grant only complete worst-case query slots. A separate start limit still applies.
    limit = min(
        query_cap - queries,
        (CAMPAIGN_START_CAP - starts) // 3,
        headroom
        // prepare.worst_case(prepare.RATES, original.billed_output_limit, 1, generations=2),
    )
    if limit < 1:
        raise ValueError("The reconciled campaign has no funded query capacity")
    return (
        original,
        step,
        fixed,
        queries,
        starts,
        accounted,
        limit,
    )


def pin(scope_hash):
    source = Path("src/eka/framework_live_authorization.py")
    text = source.read_text()
    for key, value in (
        ("APPROVED_VERTEX_SCOPE_SHA256", scope_hash),
        ("APPROVED_VERTEX_PROVENANCE_SHA256", PROVENANCE),
    ):
        before = f"{key} = None"
        if text.count(before) != 1:
            raise ValueError("Activation requires an unpinned candidate checkout")
        text = text.replace(before, f'{key} = "{value}"')
    source.write_text(text)


def activate(session, executable, fingerprint):
    if (
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != executable
        or (
            subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=no"], text=True
            )
        )
        or runtime_sha256() != fingerprint
    ):
        raise ValueError("The requested candidate commit, worktree or fingerprint differs")
    prepare.provenance(INDEXES, PROVENANCE)
    prior = active_or_closed(ORIGINAL, "scope.json")
    if sha256(private(prior, 0o600).read_bytes()).hexdigest() != ORIGINAL_SCOPE:
        raise ValueError("The original scope hash differs")
    fence(ORIGINAL)
    shared = Path.home() / ".local/share/eka/eka23-development/development-usage.sqlite3"
    with closing(sqlite3.connect(private(shared, 0o600).as_uri() + "?mode=ro", uri=True)) as db:
        plan = chain(db, session)
    original, step, fixed, queries, starts, accounted, limit = plan
    credential = digest(os.environ.get("EKA_VERTEX_ACCESS_TOKEN", ""))
    credential_handle(original.model_copy(update={"credential_binding": credential}))
    begin, end = activation_window(step, fixed, int(time()))
    root = session / f"grant-{step}"
    root.mkdir(mode=0o700)
    scope_file = root / "scope.json"
    scope = VertexScope.model_validate(
        {
            **original.model_dump(),
            "reference": f"{FUNCTIONAL_QA_CONTINUATION}-{step}",
            "executable": executable,
            "runtime_sha256": fingerprint,
            "credential_binding": credential,
            "local_state": str(root / "admission"),
            "starts_at": begin,
            "expires_at": end,
            "max_queries": limit,
            "prompts": (
                [{"surface": "bearer", "profile": "wix-support", "question": WIX_RETEST_QUESTION}]
                if step >= WIX_RETEST_FIRST_SLICE
                else []
            ),
            "max_attempts": limit * 3,
            "max_wire_starts": limit * 3,
            "incremental_nano_usd": FUNCTIONAL_QA_INCREMENT - accounted,
        }
    )
    credential_handle(scope)
    raw = scope.model_dump_json().encode()
    if len(raw) > 4096:
        raise ValueError("Continuation scope exceeds the existing bound")
    scope_hash = sha256(raw).hexdigest()
    pin(scope_hash)
    with os.fdopen(os.open(scope_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as grant:
        grant.write(raw)

    def register_chain(db):
        db.execute(TABLE)
        if chain(db, session) != plan:
            raise ValueError("Campaign accounting changed during registration")
        db.execute(AUTHORITY_TABLE)
        db.execute(
            "INSERT OR IGNORE INTO framework_functional_authority VALUES (1, ?, ?, 0)",
            (AUTHORITY_REVISION, str(session)),
        )
        authority(db, session, required=True)
        db.execute(
            "INSERT INTO framework_functional_continuation VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                step,
                scope.reference,
                str(session),
                scope_hash,
                executable,
                fingerprint,
                begin,
                end,
                queries,
                starts,
                accounted,
            ),
        )

    prepare.register(scope, scope_hash, continuation=register_chain)
    (session / "active-grant").write_text(f"{root}\n")
    print(f"Functional campaign window {begin} {end}; exact scope {scope_hash}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("activate")
    start.add_argument("executable")
    start.add_argument("fingerprint")
    stop = commands.add_parser("fence")
    stop.add_argument("grant", type=Path)
    commands.add_parser("revoke")
    args = parser.parse_args()
    if os.environ.get("SANDBOX_NAME") != "eka-dev":
        raise ValueError("Use only the authorized eka-dev sandbox")
    session = private_session(args.session)
    if args.command == "activate":
        activate(session, args.executable, args.fingerprint)
    elif args.command == "revoke":
        revoke(session)
    else:
        if args.grant.parent != session or not re.fullmatch(r"grant-[1-9][0-9]*", args.grant.name):
            raise ValueError("Fence only a grant of this engineering session")
        fence(args.grant)


if __name__ == "__main__":
    main()
