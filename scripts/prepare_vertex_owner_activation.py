"""Prepare an exact Vertex owner scope and register it only after the activation gates."""

import argparse
import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from pathlib import Path
from time import time

from scripts.complete_vertex_license import checked_indexes
from src.eka import development_spend as spend
from src.eka.anthropic_runtime import _sandbox_only
from src.eka.development_quota import REQUEST_BYTES, token_reserve
from src.eka.framework_gemini import (
    PAID_LINK_SCHEMA,
    runtime_sha256,
    valid_generation_version,
)
from src.eka.framework_live_authorization import (
    APPROVED_LIVE_SCOPE_SHA256,
    APPROVED_VERTEX_PROVENANCE_SHA256,
    APPROVED_VERTEX_SCOPE_SHA256,
)
from src.eka.framework_pipeline import strict_json
from src.eka.framework_profiles import LOCK_SHA256
from src.eka.framework_recording import (
    LIVE_ADMISSION_SCHEMA,
    LIVE_OWNER_ADMISSION_SCHEMA,
    RecordingScope,
    RecordingUsage,
)
from src.eka.framework_vertex import (
    FUNCTIONAL_QA_CUMULATIVE,
    FUNCTIONAL_QA_INCREMENT,
    FUNCTIONAL_QA_LINK_SCHEMA,
    FUNCTIONAL_QA_QUERIES,
    FUNCTIONAL_QA_REFERENCE,
    FUNCTIONAL_QA_SECONDS,
    FUNCTIONAL_QA_STARTS,
    GROUNDED_OWNER_QUESTIONS,
    GROUNDED_OWNER_REFERENCE,
    GROUNDED_OWNER_REFERENCES,
    GROUNDED_OWNER_STARTS,
    OWNER_PRODUCT_CUMULATIVE,
    OWNER_PRODUCT_INCREMENT,
    OWNER_PRODUCT_QUESTIONS,
    OWNER_PRODUCT_REFERENCE,
    OWNER_PRODUCT_SECONDS,
    OWNER_PRODUCT_STARTS,
    OWNER_RECONFIRMATION_INCREMENT,
    OWNER_RECONFIRMATION_POSITIVES,
    OWNER_RECONFIRMATION_QUERIES,
    OWNER_RECONFIRMATION_REFERENCE,
    OWNER_RECONFIRMATION_REQUEST_BYTES,
    OWNER_RECONFIRMATION_STARTS,
    PRODUCT_RECOVERY_INCREMENT,
    PRODUCT_RECOVERY_QUERIES,
    PRODUCT_RECOVERY_REFERENCE,
    PRODUCT_RECOVERY_SECONDS,
    PRODUCT_RECOVERY_STARTS,
    RECONFIRMATION_REFERENCES,
    RESOURCE_OWNER_REFERENCE,
    VERTEX_RESERVATION_FLOORS,
    OwnerProductLimits,
    PaidVertexWire,
    VertexScope,
    credential_handle,
    functional_qa_headroom,
)
from src.eka.framework_vertex_index import PROFILE, PROJECT, REFERENCE, verified_provenance
from src.eka.ingest import digest
from src.eka.knowledge import EMPLOYEE, ROUTINE, WIX
from src.eka.knowledge_anthropic import open_scope
from src.eka.knowledge_gemini import MAX_OUTPUT

TARIFF = "https://cloud.google.com/model-garden/pricing"
PUBLIC_RATES = (300, 275, 1650)
RATES = VERTEX_RESERVATION_FLOORS
OWNER_CAP = 1_000_000_000
OWNER_PRODUCT_LIMITS = OwnerProductLimits(
    migration_nano_usd=3_000_000_000,
    engineering_nano_usd=10_000_000_000,
    owner_nano_usd=6_000_000_000,
    combined_nano_usd=19_000_000_000,
)
ORIGINAL_OWNER = "customer-framework-vertex-owner-7832543330"
FRESH_OWNER = "customer-framework-vertex-owner-7848030405"
ENGINEERING_OWNER = "customer-framework-vertex-engineering-7849175743"
ENGINEERING_FOLLOWUP = ENGINEERING_OWNER + "-followup"
ENGINEERING_GUIDANCE = ENGINEERING_OWNER + "-guidance"
ENGINEERING_API = ENGINEERING_OWNER + "-api-confirm"
ENGINEERING_REFERENCES = {
    ENGINEERING_OWNER,
    ENGINEERING_FOLLOWUP,
    ENGINEERING_GUIDANCE,
    ENGINEERING_API,
}
ENGINEERING_RESERVE = 918_284_800
GUIDANCE_RESERVE = ENGINEERING_RESERVE // 4
API_RESERVE = 2 * GUIDANCE_RESERVE
ENGINEERING_TIMEBOX = 4 * 3600
FUNCTIONAL_ENGINEERING_END = int(datetime.fromisoformat("2026-12-19T11:26:59+00:00").timestamp())
PRODUCT_SCOPE = "5cbd79f5be2325202d6144bc39e44c9c4eb93be9ed93cf63f1f6af80f88325e7"
CLOSED_GROUNDED_TRIAL = Path("/tmp/eka-vertex-owner.dMLU6AWX")
CLOSED_GROUNDED_TRIAL_SCOPE = "ec9d198c65bf76817667e9643b409dae470cbb78a8640130efdb5306b0f46d71"
CLOSED_GROUNDED_TRIAL_ADMISSION = "2e9388aad3bbaf4bc8a4469539d31f8cbd527269ad7f94a8cfea07249de8f8b3"
PRODUCT_EXPIRY = int(datetime.fromisoformat("2026-12-18T22:24:01+00:00").timestamp())
FIRST_SCOPE = "f89f3dfd4080d6a49abec941b15040fc9c869f80d1b264641ff62ec9607800f4"
FIRST_REQUEST = "285f7db6-80e1-41cb-a7e6-baf4c5a5706e"
FIRST_EXPIRY = 1797608118
FRESH_EXPIRY = 1797619176
FIRST_COST = 4_033_700
MIGRATION_CAP = 3_000_000_000
CUMULATIVE_CAP = 10_000_000_000
PROMPTS = (
    (
        "browser",
        EMPLOYEE,
        "I'm expecting a baby. What leave benefits are available to US employees, and how do I apply?",
    ),
    ("browser", WIX, "Has free shipping been applied to my order?"),
    ("bearer", EMPLOYEE, "What does GitLab sell?"),
    ("bearer", WIX, "What is Wix?"),
)


def prompts_for(reference):
    if reference.startswith(f"{PRODUCT_RECOVERY_REFERENCE}-") or reference in (
        {OWNER_PRODUCT_REFERENCE, FUNCTIONAL_QA_REFERENCE} | GROUNDED_OWNER_REFERENCES
    ):
        return ()
    if reference == ENGINEERING_GUIDANCE:
        return (PROMPTS[1],)
    if reference == ENGINEERING_API:
        return PROMPTS[2:]
    return PROMPTS


def worst_case(
    rates, output_limit, queries=len(PROMPTS), *, generations=1, structured_bytes=REQUEST_BYTES
):
    embedding = token_reserve(" " * REQUEST_BYTES)
    structured = token_reserve(" " * structured_bytes)
    return queries * (
        embedding * rates[0]
        + generations * (structured * rates[1] + (output_limit + MAX_OUTPUT) * rates[2])
    )


def provenance(indexes, expected):
    data = (indexes / "vertex-provenance.json").read_bytes()
    manifest = strict_json(data)
    checksums = verified_provenance(indexes, expected, manifest["model_version_id"])
    checked_indexes(indexes, checksums)
    return manifest


def local_ledger(scope, scope_hash):
    directory = Path(scope.local_state)
    if directory.resolve() != directory or directory == Path(scope.paid_state):
        raise ValueError("Use a separate canonical owner admission directory")
    name = scope.approval + ":" + scope_hash[:24]
    limits = RecordingScope(
        directory.name, name, scope.max_queries, scope.max_attempts, tuple(scope.profiles)
    )
    existing = os.path.lexists(directory)
    if existing and not (directory / "development-usage.sqlite3").is_file():
        raise ValueError("The existing admission directory is not a registered owner state")
    usage = RecordingUsage(
        directory,
        scope.max_attempts,
        limits,
        provision_resource=scope.reference == RESOURCE_OWNER_REFERENCE,
    )
    with closing(usage.connect()) as db, db:
        if not existing:
            db.executescript(
                LIVE_OWNER_ADMISSION_SCHEMA if scope.allow_repeats else LIVE_ADMISSION_SCHEMA
            )
            db.execute("UPDATE framework_window SET expires=?", (scope.expires_at,))
            db.execute(
                "INSERT INTO framework_live_lease VALUES (1, ?, ?, ?)",
                (scope_hash, scope.starts_at, scope.expires_at),
            )
        if db.execute(
            "SELECT scope_sha256, starts, expires FROM framework_live_lease"
        ).fetchall() != [(scope_hash, scope.starts_at, scope.expires_at)]:
            raise ValueError("Existing admission scope differs")


def verify_first_owner_attempt(db):
    lease = db.execute(
        "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?", (ORIGINAL_OWNER,)
    ).fetchone()
    rows = db.execute(
        """SELECT l.request_id, l.stage, l.launch_state, a.http_status, a.outcome,
                  a.version, s.reported_input, s.reported_output, s.accounted
           FROM framework_paid_link l JOIN development_attempt a ON a.id=l.attempt_id
           JOIN development_spend s USING(attempt_id) WHERE l.reference=?
           ORDER BY l.attempt_id""",
        (ORIGINAL_OWNER,),
    ).fetchall()
    if (
        time() < FIRST_EXPIRY
        or lease != (FIRST_SCOPE,)
        or rows
        != [
            (FIRST_REQUEST, "embedding", "started", 200, "ok", None, 22, 0, 6_600),
            (
                FIRST_REQUEST,
                "generation",
                "started",
                200,
                "ok",
                ROUTINE,
                2654,
                778,
                FIRST_COST - 6_600,
            ),
        ]
    ):
        raise ValueError("The immutable first owner attempt or historical lease differs")


def engineering_ends(db, reference=ENGINEERING_FOLLOWUP):
    checkout = Path("/tmp/eka-vertex-integration-recovery")
    state = Path((checkout / ".engineering-session").read_text().strip())
    raw = (state / "scope.json").read_bytes()
    first = strict_json(raw)
    if first["reference"] != ENGINEERING_OWNER or db.execute(
        "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?", (ENGINEERING_OWNER,)
    ).fetchone() != (sha256(raw).hexdigest(),):
        raise ValueError("The initial engineering grant is unavailable")
    prior = {ENGINEERING_OWNER: 8}
    if reference in {ENGINEERING_GUIDANCE, ENGINEERING_API}:
        prior[ENGINEERING_FOLLOWUP] = 8
    if reference == ENGINEERING_API:
        prior[ENGINEERING_GUIDANCE] = 2
    for ref, expected in prior.items():
        starts, settled = db.execute(
            """SELECT count(*), count(s.reported_input) FROM framework_paid_link l
               JOIN development_spend s USING(attempt_id) WHERE l.reference=?""",
            (ref,),
        ).fetchone()
        if (starts, settled) != (expected, expected):
            raise ValueError("Reconcile every reservation in each prior engineering tranche")
    attempts, accounted = db.execute(
        """SELECT count(*), coalesce(sum(s.accounted),0) FROM framework_paid_link l
           JOIN development_spend s USING(attempt_id) WHERE l.reference IN (?,?,?,?)""",
        tuple(sorted(ENGINEERING_REFERENCES)),
    ).fetchone()
    starts = 2 * len(prompts_for(reference))
    reserve = (starts // 2) * GUIDANCE_RESERVE
    if attempts + starts > 200 or accounted + reserve > 10_000_000_000:
        raise ValueError("The supplemental engineering starts or spend are exhausted")
    return first["starts_at"] + ENGINEERING_TIMEBOX


def verify_owner_product_history(db):
    verify_first_owner_attempt(db)
    rows = db.execute(
        """SELECT l.reference, count(*), count(s.reported_input),
                  sum(l.launch_state = 'started')
           FROM framework_paid_link l JOIN development_spend s USING(attempt_id)
           WHERE l.reference LIKE 'customer-framework-vertex-owner-%'
             AND l.reference != ?
           GROUP BY l.reference ORDER BY l.reference""",
        (OWNER_PRODUCT_REFERENCE,),
    ).fetchall()
    if time() < FRESH_EXPIRY or rows != [(ORIGINAL_OWNER, 2, 2, 2), (FRESH_OWNER, 2, 2, 2)]:
        raise ValueError("Previous owner leases must be expired and fully reconciled")
    if db.execute(
        """SELECT 1 FROM framework_paid_link l JOIN development_spend s USING(attempt_id)
           WHERE l.reference LIKE 'customer-framework-vertex-engineering-%'
             AND s.reported_input IS NULL LIMIT 1"""
    ).fetchone():
        raise ValueError("The previous engineering holds must be reconciled")


def functional_qa_duration(starts_at):
    duration = min(FUNCTIONAL_QA_SECONDS, FUNCTIONAL_ENGINEERING_END - starts_at)
    if duration <= 0:
        raise ValueError("The functional QA engineering authorization has expired")
    return duration


def verify_functional_qa_history(db):
    verify_owner_product_history(db)
    product = db.execute(
        """SELECT count(*), count(s.reported_input), sum(s.accounted)
           FROM framework_paid_link l JOIN development_spend s USING(attempt_id)
           WHERE l.reference=? AND l.launch_state='started'""",
        (OWNER_PRODUCT_REFERENCE,),
    ).fetchone()
    if (
        time() < PRODUCT_EXPIRY
        or product != (31, 31, 24_121_150)
        or db.execute(
            "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?",
            (OWNER_PRODUCT_REFERENCE,),
        ).fetchone()
        != (PRODUCT_SCOPE,)
    ):
        raise ValueError("The closed owner product session differs from its published record")


def verify_grounded_owner_activation(db, reference=GROUNDED_OWNER_REFERENCE):
    from scripts.prepare_vertex_functional_continuation import chain, closed_grant, private

    if reference not in GROUNDED_OWNER_REFERENCES:
        raise ValueError("Unrecognized grounded owner authorization")
    reconfirmation = reference in RECONFIRMATION_REFERENCES
    if reconfirmation:
        ledger = private(
            CLOSED_GROUNDED_TRIAL / "admission.closed/development-usage.sqlite3", 0o600
        )
        if sha256(ledger.read_bytes()).hexdigest() != CLOSED_GROUNDED_TRIAL_ADMISSION:
            raise ValueError("The closed owner trial differs from its immutable evidence")
        _, queries, starts, accounted = closed_grant(
            db, CLOSED_GROUNDED_TRIAL, GROUNDED_OWNER_REFERENCE, CLOSED_GROUNDED_TRIAL_SCOPE
        )
        if (queries, starts, accounted) != (12, 23, 28_650_000):
            raise ValueError("The closed owner trial accounting differs")

    verify_functional_qa_history(db)
    _, step, _, queries, starts, accounted, _ = chain(db, Path("/tmp/eka-vertex-owner.IWhsIvHD"))
    if (step, queries, starts, accounted) != (14, 48, 111, 359_022_350):
        raise ValueError("The last closed engineering slice and cumulative accounting differ")
    if db.execute(
        "SELECT 1 FROM framework_paid_lease WHERE reference IN (?, ?)",
        (OWNER_RECONFIRMATION_REFERENCE, RESOURCE_OWNER_REFERENCE)
        if reconfirmation
        else (reference, reference),
    ).fetchone():
        raise ValueError("The grounded owner lease has already been registered")
    if db.execute(
        "SELECT token_limit FROM development_billed_output_limit WHERE model=?", (ROUTINE,)
    ).fetchone() != (spend.MAX_MODEL_OUTPUT,) or not spend.active(db):
        raise ValueError("The shared reservation controls are unavailable")
    accounted_total = db.execute(
        "SELECT coalesce(sum(accounted),0) FROM development_spend"
    ).fetchone()[0]
    available = min(
        OWNER_RECONFIRMATION_INCREMENT if reconfirmation else OWNER_PRODUCT_INCREMENT,
        OWNER_PRODUCT_CUMULATIVE - accounted_total,
        OWNER_PRODUCT_LIMITS.remaining(db),
    )
    single = worst_case(
        RATES,
        spend.MAX_MODEL_OUTPUT,
        1,
        generations=2,
        structured_bytes=OWNER_RECONFIRMATION_REQUEST_BYTES if reconfirmation else REQUEST_BYTES,
    )
    complete_queries = OWNER_RECONFIRMATION_POSITIVES if reconfirmation else 1
    if available < complete_queries * single:
        raise ValueError("The required complete three-stage queries must be affordable")
    return available, single


def product_recovery_plan(db):
    from scripts.prepare_vertex_functional_continuation import chain, closed_grant, private

    verify_functional_qa_history(db)
    _, step, _, queries, starts, accounted, _ = chain(db, Path("/tmp/eka-vertex-owner.IWhsIvHD"))
    if (step, queries, starts, accounted) != (14, 48, 111, 359_022_350):
        raise ValueError("Closed engineering accounting differs")
    _, queries, starts, accounted = closed_grant(
        db,
        Path("/tmp/eka-vertex-owner.XXGXWLWt"),
        RESOURCE_OWNER_REFERENCE,
        "e85e01946cbdf5de2fcb52f5c4b7a0158e8019a649b0f2372439063f64450739",
    )
    if (queries, starts, accounted) != (8, 19, 32_496_150):
        raise ValueError("Closed resource-based owner accounting differs")
    previous = dict(
        db.execute(
            "SELECT reference, scope_sha256 FROM framework_paid_lease WHERE reference LIKE ?",
            (f"{PRODUCT_RECOVERY_REFERENCE}-%",),
        )
    )
    queries = starts = accounted = 0
    for slot in range(1, len(previous) + 1):
        reference = f"{PRODUCT_RECOVERY_REFERENCE}-{slot}"
        expected = previous.get(reference)
        matches = []
        for path in Path("/tmp").glob("eka-vertex-owner.*/scope.json.closed"):
            if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.geteuid():
                continue
            if path.stat().st_mode & 0o777 != 0o600:
                continue
            if sha256(private(path, 0o600).read_bytes()).hexdigest() == expected:
                matches.append(path.parent)
        if len(matches) != 1:
            raise ValueError(
                "The previous product recovery lease must be fenced and uniquely matched"
            )
        _, used_queries, used_starts, cost = closed_grant(db, matches[0], reference, expected)
        queries += used_queries
        starts += used_starts
        accounted += cost
    total = db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0]
    available = min(
        PRODUCT_RECOVERY_INCREMENT - accounted,
        FUNCTIONAL_QA_CUMULATIVE - total,
        functional_qa_headroom(db),
    )
    single = worst_case(
        RATES,
        spend.MAX_MODEL_OUTPUT,
        1,
        generations=2,
        structured_bytes=OWNER_RECONFIRMATION_REQUEST_BYTES,
    )
    remaining = min(PRODUCT_RECOVERY_QUERIES - queries, (PRODUCT_RECOVERY_STARTS - starts) // 3)
    if remaining < 1 or available < single:
        raise ValueError(
            "Product recovery lacks funding or admission capacity for a complete query"
        )
    return f"{PRODUCT_RECOVERY_REFERENCE}-{len(previous) + 1}", remaining, available


def register(scope, scope_hash, *, continuation=None):
    path = Path(scope.paid_state) / "development-usage.sqlite3"
    if (
        path.resolve(strict=True) != path
        or path.stat().st_uid != os.geteuid()
        or path.stat().st_mode & 0o777 != 0o600
    ):
        raise ValueError("Use the existing owner-only paid ledger")
    # Use the existing reservation lock, SQLite transaction, and budget identity.
    # The paid ledger is changed only in this explicit registration operation.
    budget = scope.budget_type()(
        scope.reference,
        scope.starts_at,
        scope.expires_at,
        scope.cumulative_nano_usd,
        *RATES,
        scope.tariff_record,
    )
    with (
        path.open("rb") as lock,
        closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        db,
    ):
        flock(lock, LOCK_EX | LOCK_NB)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if not spend.active(db) or db.execute(
            "SELECT token_limit FROM development_billed_output_limit WHERE model=?", (ROUTINE,)
        ).fetchone() != (scope.billed_output_limit,):
            raise ValueError("Shared window or billed-output limit does not match")
        counts = db.execute(
            """SELECT count(*), coalesce(sum(m.started),0), count(m.vector),
                      count(CASE WHEN s.reported_input IS NOT NULL AND a.outcome='ok' THEN 1 END),
                      coalesce(sum(s.accounted),0)
               FROM eka_vertex_migration_result m JOIN development_attempt a ON a.id=m.attempt_id
               JOIN development_spend s ON s.attempt_id=m.attempt_id WHERE m.reference=?""",
            (REFERENCE,),
        ).fetchone()
        if counts[:4] != (4147, 4147, 4147, 4147) or counts[4] > MIGRATION_CAP:
            raise ValueError("The migration ledger is incomplete or exceeds its ceiling")
        if db.execute(
            """SELECT 1 FROM development_attempt a LEFT JOIN development_spend s ON a.id=s.attempt_id
               WHERE a.started>=? AND s.attempt_id IS NULL LIMIT 1""",
            (spend.START,),
        ).fetchone():
            raise ValueError("The paid ledger contains unreconciled attempts")
        if scope.reference == FRESH_OWNER or scope.reference in ENGINEERING_REFERENCES:
            verify_first_owner_attempt(db)
        if scope.reference in {
            ENGINEERING_FOLLOWUP,
            ENGINEERING_GUIDANCE,
            ENGINEERING_API,
        } and scope.expires_at > engineering_ends(db, scope.reference):
            raise ValueError("The follow-up grant exceeds the original engineering timebox")
        total = db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0]
        functional = getattr(scope, "grounded_qa", False)
        grounded_owner = getattr(scope, "grounded_owner", False)
        product_recovery = getattr(scope, "product_recovery", False)
        # The owner lease admits up to 12 sequential questions. Reserve against
        # actual starts and settled costs rather than reserving 12 worst cases.
        needed = worst_case(
            RATES,
            scope.billed_output_limit,
            (OWNER_RECONFIRMATION_POSITIVES if scope.owner_reconfirmation else 1)
            if grounded_owner or product_recovery
            else scope.max_queries,
            generations=2 if functional else 1,
            structured_bytes=scope.structured_request_bytes,
        )
        if functional:
            db.execute(FUNCTIONAL_QA_LINK_SCHEMA)
            if grounded_owner:
                verify_grounded_owner_activation(db, scope.reference)
            elif product_recovery:
                if (
                    scope.reference,
                    scope.max_queries,
                    scope.incremental_nano_usd,
                ) != product_recovery_plan(db):
                    raise ValueError("Product recovery capacity changed before registration")
            else:
                verify_functional_qa_history(db)
                if needed > functional_qa_headroom(db):
                    raise ValueError("Functional QA aggregate ceiling is unavailable")
                if continuation is None and scope.expires_at > FUNCTIONAL_ENGINEERING_END:
                    raise ValueError("Functional QA timebox is unavailable")
        if scope.owner_product is not None:
            if not grounded_owner:
                verify_owner_product_history(db)
            if needed > scope.owner_product.remaining(db):
                raise ValueError("The owner reservation exceeds an approved aggregate ceiling")
        if needed > scope.incremental_nano_usd or total + needed > scope.cumulative_nano_usd:
            raise ValueError("The owner reservation including historical holds exceeds a ceiling")

        tables = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('framework_paid_lease','framework_paid_link')"
        ).fetchall()
        if not tables:
            for statement in PAID_LINK_SCHEMA.strip().split(";")[:-1]:
                db.execute(statement)
        elif len(tables) != 2:
            raise ValueError("Incomplete shared framework spending schema")
        existing = db.execute(
            "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?", (scope.reference,)
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO development_spend_approval VALUES (?,?)",
                (scope.reference, budget.binding),
            )
            db.execute(
                "INSERT INTO framework_paid_lease VALUES (?,?)", (scope.reference, scope_hash)
            )
        elif existing != (scope_hash,):
            raise ValueError("The owner reference has an existing different lease")
        budget.confirm(db)
        if continuation is not None:
            continuation(db)
        local_ledger(scope, scope_hash)
    print(
        f"Registered {scope.reference}, worst-case reservation {needed} nano-USD, expiry {scope.expires_at}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", type=Path)
    parser.add_argument("provenance_sha256")
    parser.add_argument("scope", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    draft = actions.add_parser("draft")
    session_type = draft.add_mutually_exclusive_group()
    session_type.add_argument(
        "--fresh", action="store_true", help="Use only the follow-up owner authorization 7848030405"
    )
    session_type.add_argument(
        "--engineering",
        action="store_true",
        help="Use the bounded four-question engineering tranche under 7849175743",
    )
    session_type.add_argument(
        "--engineering-followup",
        action="store_true",
        help="Use the reconciled engineering correction tranche",
    )
    session_type.add_argument(
        "--engineering-guidance",
        action="store_true",
        help="Recheck only the approved Wix browser guidance",
    )
    session_type.add_argument(
        "--engineering-api",
        action="store_true",
        help="Confirm both approved bearer cases on the final runtime",
    )
    session_type.add_argument(
        "--owner-product", action="store_true", help="Use owner product authority 7851875327"
    )
    session_type.add_argument(
        "--grounded-owner", action="store_true", help="Use controlled owner trial 8175583434"
    )
    session_type.add_argument(
        "--owner-reconfirmation",
        action="store_true",
        help="Use targeted OA1–OA4 owner reconfirmation",
    )
    session_type.add_argument(
        "--functional-qa",
        action="store_true",
        help="Use the three-stage engineering authority 7860027353",
    )
    session_type.add_argument("--product-recovery", action="store_true")
    draft.add_argument("local_state", type=Path)
    draft.add_argument("starts_at", type=int)
    draft.add_argument(
        "--model-version", help="Exact approved version, when available before dispatch"
    )
    actions.add_parser("register")
    preflight = actions.add_parser("preflight-grounded")
    preflight.add_argument("--owner-reconfirmation", action="store_true")
    actions.add_parser("preflight-product-recovery")
    actions.add_parser("archive-grounded")
    args = parser.parse_args()
    _sandbox_only()
    if os.environ.get("SANDBOX_NAME") != "eka-dev":
        parser.error("Run in the authorized eka-dev sandbox")
    if args.action == "archive-grounded":
        from scripts.prepare_vertex_functional_continuation import (
            active_or_closed,
            fence,
            private,
            private_session,
        )

        session = private_session(args.scope.parent)
        if args.scope != session / "scope.json":
            raise ValueError("Use the exact owner scope path")
        saved = private(active_or_closed(session, "scope.json"), 0o600)
        archived = VertexScope.model_validate_json(saved.read_bytes())
        if not (archived.grounded_owner or archived.product_recovery):
            raise ValueError("Expected only the controlled grounded owner trial")
        fence(session)
        print(f"Owner trial fenced in {session}", flush=True)
        return
    manifest = provenance(args.indexes, args.provenance_sha256)
    shared = Path.home().resolve() / ".local/share/eka/eka23-development"
    if args.action == "preflight-product-recovery":
        with closing(
            sqlite3.connect((shared / "development-usage.sqlite3").as_uri() + "?mode=ro", uri=True)
        ) as db:
            reference, admissions, available = product_recovery_plan(db)
        print(f"{reference}: {admissions} admissions, {available} nano-USD headroom")
        return
    if args.action == "preflight-grounded":
        with closing(
            sqlite3.connect((shared / "development-usage.sqlite3").as_uri() + "?mode=ro", uri=True)
        ) as db:
            available, single = verify_grounded_owner_activation(
                db,
                RESOURCE_OWNER_REFERENCE if args.owner_reconfirmation else GROUNDED_OWNER_REFERENCE,
            )
        print(
            f"Grounded owner preflight passed. Headroom {available} nano-USD. One query reserves at most {single} nano-USD."
        )
        return
    executable = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if args.action == "draft":
        if not time() < args.starts_at < time() + 3600:
            parser.error("Choose a near-future owner start when the owner is ready")
        if args.model_version is not None and not valid_generation_version(args.model_version):
            parser.error("Use the exact independently established Vertex response version")
        if args.product_recovery:
            with closing(
                sqlite3.connect(
                    (shared / "development-usage.sqlite3").as_uri() + "?mode=ro", uri=True
                )
            ) as db:
                owner_reference, remaining, incremental_cap = product_recovery_plan(db)
        elif args.functional_qa:
            owner_reference, incremental_cap = FUNCTIONAL_QA_REFERENCE, FUNCTIONAL_QA_INCREMENT
            seconds_remaining = functional_qa_duration(args.starts_at)
        elif args.owner_reconfirmation:
            owner_reference, incremental_cap = (
                RESOURCE_OWNER_REFERENCE,
                OWNER_RECONFIRMATION_INCREMENT,
            )
        elif args.grounded_owner:
            owner_reference, incremental_cap = GROUNDED_OWNER_REFERENCE, OWNER_PRODUCT_INCREMENT
        elif args.owner_product:
            owner_reference, incremental_cap = OWNER_PRODUCT_REFERENCE, OWNER_PRODUCT_INCREMENT
        elif args.engineering_api:
            owner_reference, incremental_cap = ENGINEERING_API, API_RESERVE
        elif args.engineering_guidance:
            owner_reference, incremental_cap = ENGINEERING_GUIDANCE, GUIDANCE_RESERVE
        elif args.engineering_followup:
            owner_reference, incremental_cap = ENGINEERING_FOLLOWUP, ENGINEERING_RESERVE
        elif args.engineering:
            owner_reference, incremental_cap = ENGINEERING_OWNER, ENGINEERING_RESERVE
        elif args.fresh:
            owner_reference, incremental_cap = FRESH_OWNER, OWNER_CAP - FIRST_COST
        else:
            owner_reference, incremental_cap = ORIGINAL_OWNER, OWNER_CAP
        if owner_reference != ORIGINAL_OWNER:
            if args.model_version != ROUTINE:
                parser.error(
                    "The follow-up grant must pin the observed Gemini 3.1 Flash-Lite version"
                )
            with closing(
                sqlite3.connect(
                    (shared / "development-usage.sqlite3").as_uri() + "?mode=ro", uri=True
                )
            ) as db:
                if owner_reference in GROUNDED_OWNER_REFERENCES:
                    verify_grounded_owner_activation(db, owner_reference)
                elif args.product_recovery:
                    pass  # Draft planning above reconciles all prior scopes and spend.
                elif args.owner_product or args.functional_qa:
                    if args.functional_qa:
                        verify_functional_qa_history(db)
                    else:
                        verify_owner_product_history(db)
                    if db.execute(
                        "SELECT 1 FROM framework_paid_lease WHERE reference=?", (owner_reference,)
                    ).fetchone():
                        raise ValueError("The selected campaign has already been registered")
                else:
                    verify_first_owner_attempt(db)
                if owner_reference in {ENGINEERING_FOLLOWUP, ENGINEERING_GUIDANCE, ENGINEERING_API}:
                    if args.starts_at + 3600 > engineering_ends(db, owner_reference):
                        parser.error(
                            "The fixed follow-up window would exceed the engineering timebox"
                        )
        prompts = prompts_for(owner_reference)
        seconds, queries = (
            (OWNER_PRODUCT_SECONDS, OWNER_PRODUCT_QUESTIONS)
            if args.owner_product
            else (3600, len(prompts))
        )
        if args.product_recovery:
            seconds, queries, calls, cumulative = (
                PRODUCT_RECOVERY_SECONDS,
                remaining,
                3 * remaining,
                FUNCTIONAL_QA_CUMULATIVE,
            )
        elif args.owner_reconfirmation:
            seconds, queries, calls, cumulative = (
                OWNER_PRODUCT_SECONDS,
                None,
                None,
                OWNER_PRODUCT_CUMULATIVE,
            )
        elif args.grounded_owner:
            seconds, queries, calls, cumulative = (
                OWNER_PRODUCT_SECONDS,
                GROUNDED_OWNER_QUESTIONS,
                GROUNDED_OWNER_STARTS,
                OWNER_PRODUCT_CUMULATIVE,
            )
        elif args.functional_qa:
            seconds, queries, calls, cumulative = (
                seconds_remaining,
                FUNCTIONAL_QA_QUERIES,
                FUNCTIONAL_QA_STARTS,
                FUNCTIONAL_QA_CUMULATIVE,
            )
        else:
            calls = 2 * queries
            cumulative = OWNER_PRODUCT_CUMULATIVE if args.owner_product else CUMULATIVE_CAP
        scope = VertexScope(
            approval=PaidVertexWire.disclosure,
            workspace="eka-development-original",
            terms="vertex-standard-cloud-reviewed-public",
            profiles=list((EMPLOYEE, WIX)),
            reference=owner_reference,
            provider="vertex-ai",
            starts_at=args.starts_at,
            expires_at=args.starts_at + seconds,
            max_queries=queries,
            max_attempts=calls,
            max_wire_starts=calls,
            incremental_nano_usd=incremental_cap,
            cumulative_nano_usd=cumulative,
            owner_product=OWNER_PRODUCT_LIMITS
            if args.owner_product or owner_reference in GROUNDED_OWNER_REFERENCES
            else None,
            embedding_input_rate=RATES[0],
            generation_input_rate=RATES[1],
            generation_output_rate=RATES[2],
            tariff_record=TARIFF,
            billed_output_limit=spend.MAX_MODEL_OUTPUT,
            credential_binding=digest(os.environ.get("EKA_VERTEX_ACCESS_TOKEN", "")),
            runtime_sha256=runtime_sha256(),
            executable=executable,
            index_checksums=manifest["index_sha256"],
            provenance_sha256=args.provenance_sha256,
            profile_lock=LOCK_SHA256,
            model=ROUTINE,
            model_version=args.model_version,
            embedding_revision=PROFILE.version,
            embedding_model_version=PROFILE.name,
            embedding_version_id=manifest["model_version_id"],
            project=PROJECT,
            generation_location="us",
            embedding_location="us-central1",
            local_state=str(args.local_state),
            paid_state=str(shared),
            principal="aster-operator",
            prompts=[dict(surface=s, profile=p, question=q) for s, p, q in prompts],
        )
        credential_handle(scope)
        raw = scope.model_dump_json().encode()
        if len(raw) > 4096 or args.scope.resolve() != args.scope:
            raise ValueError("Use a canonical scope path and a grant under 4096 bytes")
        with os.fdopen(
            os.open(args.scope, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as file:
            file.write(raw)
        print(f"APPROVED_VERTEX_PROVENANCE_SHA256={args.provenance_sha256}")
        print(f"APPROVED_VERTEX_SCOPE_SHA256={sha256(raw).hexdigest()}")
        return

    if (
        APPROVED_LIVE_SCOPE_SHA256 is not None
        or APPROVED_VERTEX_PROVENANCE_SHA256 != args.provenance_sha256
        or APPROVED_VERTEX_SCOPE_SHA256 is None
    ):
        raise ValueError(
            "Publish the two exact Vertex pins and preserve exclusive provider selection"
        )
    scope = open_scope(
        args.scope,
        disclosure=PaidVertexWire.disclosure,
        workspace="eka-development-original",
        terms="vertex-standard-cloud-reviewed-public",
        schema=VertexScope,
        expected_sha256=APPROVED_VERTEX_SCOPE_SHA256,
    )
    prompts = prompts_for(scope.reference)
    product = scope.reference in ({OWNER_PRODUCT_REFERENCE} | GROUNDED_OWNER_REFERENCES)
    queries, starts, seconds = (
        (OWNER_PRODUCT_QUESTIONS, OWNER_PRODUCT_STARTS, OWNER_PRODUCT_SECONDS)
        if product
        else (len(prompts), 2 * len(prompts), 3600)
    )
    cumulative = OWNER_PRODUCT_CUMULATIVE if product else CUMULATIVE_CAP
    if scope.product_recovery:
        queries, starts, seconds, cumulative = (
            scope.max_queries,
            3 * scope.max_queries,
            PRODUCT_RECOVERY_SECONDS,
            FUNCTIONAL_QA_CUMULATIVE,
        )
    elif scope.resource_based:
        queries, starts, seconds = None, None, OWNER_PRODUCT_SECONDS
    elif scope.owner_reconfirmation:
        queries, starts, seconds = (
            OWNER_RECONFIRMATION_QUERIES,
            OWNER_RECONFIRMATION_STARTS,
            OWNER_PRODUCT_SECONDS,
        )
    elif scope.grounded_owner:
        queries, starts, seconds = (
            GROUNDED_OWNER_QUESTIONS,
            GROUNDED_OWNER_STARTS,
            OWNER_PRODUCT_SECONDS,
        )
    elif scope.grounded_qa:
        queries, starts, seconds, cumulative = (
            FUNCTIONAL_QA_QUERIES,
            FUNCTIONAL_QA_STARTS,
            functional_qa_duration(scope.starts_at),
            FUNCTIONAL_QA_CUMULATIVE,
        )
    if (
        scope.executable != executable
        or scope.runtime_sha256 != runtime_sha256()
        or Path(scope.paid_state) != shared
        or scope.index_checksums != manifest["index_sha256"]
        or scope.provenance_sha256 != args.provenance_sha256
        or scope.embedding_version_id != manifest["model_version_id"]
        or (scope.embedding_input_rate, scope.generation_input_rate, scope.generation_output_rate)
        != RATES
        or (scope.model_version is not None and not valid_generation_version(scope.model_version))
        or scope.billed_output_limit != spend.MAX_MODEL_OUTPUT
        or not scope.product_recovery
        and scope.reference
        not in (
            {
                ORIGINAL_OWNER,
                FRESH_OWNER,
                OWNER_PRODUCT_REFERENCE,
                *GROUNDED_OWNER_REFERENCES,
                FUNCTIONAL_QA_REFERENCE,
            }
            | ENGINEERING_REFERENCES
        )
        or (
            scope.reference in ({FRESH_OWNER} | ENGINEERING_REFERENCES)
            and scope.model_version != ROUTINE
        )
        or not scope.product_recovery
        and scope.incremental_nano_usd
        != {
            ORIGINAL_OWNER: OWNER_CAP,
            FRESH_OWNER: OWNER_CAP - FIRST_COST,
            ENGINEERING_OWNER: ENGINEERING_RESERVE,
            ENGINEERING_FOLLOWUP: ENGINEERING_RESERVE,
            ENGINEERING_GUIDANCE: GUIDANCE_RESERVE,
            ENGINEERING_API: API_RESERVE,
            OWNER_PRODUCT_REFERENCE: OWNER_PRODUCT_INCREMENT,
            GROUNDED_OWNER_REFERENCE: OWNER_PRODUCT_INCREMENT,
            OWNER_RECONFIRMATION_REFERENCE: OWNER_RECONFIRMATION_INCREMENT,
            RESOURCE_OWNER_REFERENCE: OWNER_RECONFIRMATION_INCREMENT,
            FUNCTIONAL_QA_REFERENCE: FUNCTIONAL_QA_INCREMENT,
        }.get(scope.reference)
        or scope.cumulative_nano_usd != cumulative
        or scope.owner_product != (OWNER_PRODUCT_LIMITS if product else None)
        or (scope.max_queries, scope.max_attempts, scope.max_wire_starts)
        != (queries, starts, starts)
        or tuple((p.surface, p.profile, p.question) for p in scope.prompts) != prompts
        or scope.expires_at - scope.starts_at != seconds
        or time() >= scope.starts_at
    ):
        raise ValueError("The exact staged owner grant or future start does not match")
    register(scope, APPROVED_VERTEX_SCOPE_SHA256)


if __name__ == "__main__":
    main()
