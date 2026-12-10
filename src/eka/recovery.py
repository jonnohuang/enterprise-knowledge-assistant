"""Verify the frozen R1 recovery allowance or run an explicitly authorized phase."""

import argparse
import json
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest, sha256
from os import geteuid
from pathlib import Path
from stat import S_IMODE, S_ISREG

from .campaign import (
    CASE_TIMEOUT_SECONDS,
    EMBED_INPUT,
    FIXTURES,
    GEN_INPUT,
    MIN_ATTEMPT_INTERVAL_SECONDS,
    RATES,
    model_configuration,
)
from .hosted import MAX_OUTPUT_TOKENS, RECOVERY_INSTRUCTION

# A reviewed activation successor must name a new EAEP reference here.
RECOVERY_REFERENCE: str | None = "EAEP-2026-12-10-EKA23-RECOVERY-R1"
R1_REFERENCE = "EAEP-2026-12-09-EKA23-CAMPAIGN-R1"
R1_ROOT = Path("/home/agent/.local/share/eka/eka23-campaign-r1")
R1_ATTEMPTS = 194
R1_MANIFEST = "186399f25de6f65acfacc20eb0f324352f000dc9fbcf745396a7f0c23f8ebbd0"
R1_LEDGER_ID = "1e1f3f7007774d43a8bddd206bedb49a"
R1_HISTORY = "1c4860666e2e6e29c3f046e606f2069bfc50351def45842d9898fee6670c4137"
R1_INDEX = "9e1e0642bb49ef19c756630e6bc3fafc6548f96cd814eee57b85db22f2f5e6be"
R1_REPORT = "f69b215a97718054e1ee601e62cd39c3d0f820d056cd976b0de7ed71b2fdacc6"
PHASES = ("validation", "development", "holdout")
VALIDATION_CASES = (
    "reed-changed-procedure",
    "reed-handoff",
    "reed-missing-fact",
    "reed-conflicting",
)


def budget(queries, generations):
    return {
        "query_embeddings": queries,
        "generations": generations,
        "count_requests": queries + generations,
        "attempts": (queries + generations) * 2,
        "reserved_tokens": queries * EMBED_INPUT + generations * (GEN_INPUT + MAX_OUTPUT_TOKENS),
        "reserved_nano_usd": queries * EMBED_INPUT * RATES[0]
        + generations * (GEN_INPUT * RATES[1] + MAX_OUTPUT_TOKENS * RATES[2]),
    }


def proposal():
    phases = {
        "validation": budget(0, len(VALIDATION_CASES)),
        "development": budget(40, 80),
        "holdout": budget(40, 80),
    }
    return {
        "original_manifest_sha256": R1_MANIFEST,
        "original_ledger_id": R1_LEDGER_ID,
        "halted_history_sha256": R1_HISTORY,
        "completed_index_sha256": R1_INDEX,
        "partial_report_sha256": R1_REPORT,
        "generation_instruction_sha256": sha256(RECOVERY_INSTRUCTION.encode()).hexdigest(),
        "validation_cases_curated_only": VALIDATION_CASES,
        "phase_budgets": phases,
        "remaining_r1_ceiling": {
            "attempts": 690,
            "reserved_tokens": 618240,
            "reserved_nano_usd": 298816000,
        },
        "total": {
            key: sum(phase[key] for phase in phases.values()) for key in phases["validation"]
        },
        "models": model_configuration(),
        "minimum_attempt_interval_seconds": MIN_ATTEMPT_INTERVAL_SECONDS,
        "case_timeout_seconds": CASE_TIMEOUT_SECONDS,
        "max_actual_spend_nano_usd": 0,
        "provider_concurrency": 1,
        "retries": 0,
        "fallbacks": 0,
        "index_builds": 0,
        "browser_queries": 0,
        "validation_gate": "exact expected cited evidence groups and abstentions, no errors, owner confirms all four",
        "development_gate": "complete development report and owner freezes configuration before holdout",
    }


def proposal_digest():
    return sha256(
        json.dumps(proposal(), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class RecoveryGrant:
    reference: str
    proposal_sha256: str
    execution_sha: str


def load_grant():
    if RECOVERY_REFERENCE is None or not RECOVERY_REFERENCE.strip():
        raise ValueError("Explicit EAEP recovery authorization is required")
    if RECOVERY_REFERENCE == R1_REFERENCE:
        raise ValueError("R1 authorization cannot open recovery")
    path = R1_ROOT / "recovery-authorization.json"
    directory, info = R1_ROOT.lstat(), path.lstat()
    if (
        R1_ROOT.resolve() != R1_ROOT
        or directory.st_uid != geteuid()
        or S_IMODE(directory.st_mode) != 0o700
        or not S_ISREG(info.st_mode)
        or info.st_uid != geteuid()
        or S_IMODE(info.st_mode) != 0o600
        or info.st_nlink != 1
    ):
        raise ValueError("Recovery authorization must be private and owned by the runtime user")
    data = json.loads(path.read_bytes())
    checkout = FIXTURES.parents[1]
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=checkout):
        raise ValueError("Recovery requires a clean checkout")
    expected = RecoveryGrant(RECOVERY_REFERENCE, proposal_digest(), sha)
    if data != vars(expected):
        raise ValueError("Recovery authorization does not match this proposal and execution SHA")
    return expected


def sha256_file(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def verify_history(db):
    historical = [
        db.execute("SELECT * FROM campaign").fetchall(),
        db.execute("SELECT name FROM slots ORDER BY name").fetchall(),
        db.execute("SELECT * FROM attempts WHERE id <= ? ORDER BY id", (R1_ATTEMPTS,)).fetchall(),
    ]
    history_hash = sha256(json.dumps(historical, separators=(",", ":")).encode()).hexdigest()
    if history_hash != R1_HISTORY:
        raise ValueError("Halted R1 ledger history does not match the recovery proposal")


def verify(ledger, index, report):
    """Bind the proposal to the exact halted state without opening a writer."""
    with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        verify_history(db)
    if sha256_file(index) != R1_INDEX:
        raise ValueError("Completed index does not match the recovery proposal")
    if sha256_file(report) != R1_REPORT:
        raise ValueError("Partial development report does not match the recovery proposal")
    if sha256_file(FIXTURES / "campaign.json") != R1_MANIFEST:
        raise ValueError("Original campaign manifest does not match the recovery proposal")


def main():
    from .egress import CampaignFailure

    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", type=Path, nargs=3, metavar=("LEDGER", "INDEX", "REPORT"))
    action.add_argument("--phase", choices=PHASES)
    action.add_argument("--stop", action="store_true", help="Record an operator hard stop")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--decision", type=Path)
    args = parser.parse_args()
    try:
        if args.verify:
            verify(*args.verify)
        if args.phase or args.stop:
            from .run_recovery import authorized_run

            if args.phase and args.output is None:
                parser.error("--phase requires --output")
            return authorized_run(args.phase, args.output, args.decision)
    except (OSError, sqlite3.Error, ValueError, CampaignFailure) as exc:
        parser.error(str(exc))
    print(json.dumps({"proposal_sha256": proposal_digest(), **proposal()}, indent=2))
    return 0


if __name__ == "__main__":
    # Import via its canonical name so the runner and ledger share the activation binding.
    from .recovery import main as recovery_main

    raise SystemExit(recovery_main())
