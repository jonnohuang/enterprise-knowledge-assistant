"""Read-only verification and allowance calculation for the proposed R1 recovery."""

import argparse
import json
import sqlite3
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path

from .campaign import EMBED_INPUT, FIXTURES, GEN_INPUT, RATES
from .hosted import MAX_OUTPUT_TOKENS, RECOVERY_INSTRUCTION

R1_MANIFEST = "186399f25de6f65acfacc20eb0f324352f000dc9fbcf745396a7f0c23f8ebbd0"
R1_LEDGER_ID = "1e1f3f7007774d43a8bddd206bedb49a"
R1_HISTORY = "1c4860666e2e6e29c3f046e606f2069bfc50351def45842d9898fee6670c4137"
R1_INDEX = "9e1e0642bb49ef19c756630e6bc3fafc6548f96cd814eee57b85db22f2f5e6be"
R1_REPORT = "f69b215a97718054e1ee601e62cd39c3d0f820d056cd976b0de7ed71b2fdacc6"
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
        "total": {
            key: sum(phase[key] for phase in phases.values()) for key in phases["validation"]
        },
        "authorization_status": "proposed; no recovery dispatch entry point",
    }


def sha256_file(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def verify(ledger, index, report):
    """Bind the proposal to the exact halted state without opening a writer."""
    with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        historical = [
            db.execute("SELECT * FROM campaign").fetchall(),
            db.execute("SELECT name FROM slots ORDER BY name").fetchall(),
            db.execute("SELECT * FROM attempts ORDER BY id").fetchall(),
        ]
    history_hash = sha256(json.dumps(historical, separators=(",", ":")).encode()).hexdigest()
    if history_hash != R1_HISTORY:
        raise ValueError("Halted R1 ledger history does not match the recovery proposal")
    if sha256_file(index) != R1_INDEX:
        raise ValueError("Completed index does not match the recovery proposal")
    if sha256_file(report) != R1_REPORT:
        raise ValueError("Partial development report does not match the recovery proposal")
    if sha256_file(FIXTURES / "campaign.json") != R1_MANIFEST:
        raise ValueError("Original campaign manifest does not match the recovery proposal")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, nargs=3, metavar=("LEDGER", "INDEX", "REPORT"))
    args = parser.parse_args()
    if args.verify:
        try:
            verify(*args.verify)
        except (OSError, sqlite3.Error, ValueError) as exc:
            parser.error(str(exc))
    print(json.dumps(proposal(), indent=2))


if __name__ == "__main__":
    main()
