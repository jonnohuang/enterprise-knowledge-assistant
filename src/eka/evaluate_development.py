"""Compare synthetic development cases, freeze a runtime, and evaluate held-out cases."""

import argparse
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import development, gemini_http
from .development import DevelopmentRuntime
from .egress import CampaignFailure
from .evaluate_hosted import evaluate_case, evidence_groups, ratio, score
from .retrieval import IndexUnavailable, VectorStore

PILOT = (
    "reed-changed-procedure",
    "reed-handoff",
    "reed-missing-fact",
    "reed-conflicting",
    "fen-symptom",
    "moss-unknown-version",
)
PAUSE = {
    "authentication",
    "circuit_open",
    "exhausted",
    "forbidden",
    "index",
    "limit",
    "model_unavailable",
    "provider_rejected",
    "quota",
    "quota_unconfigured",
    "security",
}


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _configuration(runtime, database):
    with VectorStore(database, read_only=True) as store:
        build = runtime.campaign.verify_index(store, runtime.embedding)
    return {
        "model": runtime.transport.model,
        "instruction_sha256": _digest(development.INSTRUCTION),
        "provider_sources": {
            module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for module in (development, gemini_http)
        },
        "top_k": development.TOP_K,
        "embedding_profile": asdict(runtime.embedding.profile),
        "build": asdict(build),
        "fixtures": runtime.campaign.manifest_hash,
    }


@contextmanager
def _report_lock(path):
    descriptor = os.open(path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as lock:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            raise ValueError("This evaluation report is in use") from None
        yield


def _save(path, report):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as file:
        staged = Path(file.name)
        try:
            json.dump(report, file, indent=2, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def _run_case(runtime, database, row):
    retrieval, ranked = evaluate_case(runtime, database, row, "retrieval", None)
    if ranked is None:
        end_to_end = {
            **retrieval,
            "stage": "end_to_end",
            "failure": "retrieval",
            "error": retrieval.get("error", "index"),
            "elapsed_ms": 0,
        }
    else:
        end_to_end, _ = evaluate_case(runtime, database, row, "end_to_end", ranked)
        end_to_end["elapsed_ms"] += retrieval["elapsed_ms"]
    cited = {item["document_id"] for item in end_to_end.get("evidence", ())}
    groups = evidence_groups(row, cited)
    end_to_end.update(cited_groups_hit=sum(groups), cited_groups_total=len(groups))
    return [retrieval, end_to_end]


def run(runtime, database, phase, report_path, *, frozen=None):
    split = "development" if phase == "pilot" else phase
    rows = [row for row in runtime.campaign.cases[split] if phase != "pilot" or row["id"] in PILOT]
    config = _configuration(runtime, database)
    if phase == "holdout":
        if frozen is None or frozen["configuration"] != config:
            raise ValueError("Holdout requires the frozen development configuration")
        runtime.transport.version = frozen["version"]
    key = {"configuration": config, "phase": phase, "case_ids": [row["id"] for row in rows]}
    with _report_lock(report_path):
        report = (
            json.loads(report_path.read_text(encoding="utf-8"))
            if report_path.exists()
            else {**key, "version": None, "cases": {}}
        )
        if any(report.get(field) != value for field, value in key.items()):
            raise ValueError("Evaluation report belongs to a different configuration or split")
        if report["version"]:
            if runtime.transport.version not in (None, report["version"]):
                raise ValueError("Evaluation model version changed")
            runtime.transport.version = report["version"]
        for row in rows:
            attempts = report["cases"].get(row["id"], [])
            if attempts and "error" not in attempts[-1][-1]:
                continue
            outcome = _run_case(runtime, database, row)
            report["cases"][row["id"]] = [*attempts, outcome]
            report["version"] = runtime.transport.version
            _save(report_path, report)
            result = outcome[-1]
            error = result.get("error")
            print(row["id"], error or result["status"], result.get("elapsed_ms"), flush=True)
            if error in PAUSE:
                break
    return report


def summary(report):
    cases = [attempts[-1] for attempts in report["cases"].values()]
    rows = [result for case in cases for result in case]
    metrics = score(rows, {})
    del metrics["curated"]
    metrics["end_to_end"]["cited_fact_group_coverage"] = ratio(
        sum(case[-1]["cited_groups_hit"] for case in cases),
        sum(case[-1]["cited_groups_total"] for case in cases),
    )
    return {
        "phase": report["phase"],
        "requested_cases": len(report["case_ids"]),
        "attempted_cases": len(cases),
        "attempts": sum(len(attempts) for attempts in report["cases"].values()),
        "model": report["configuration"]["model"],
        "version": report["version"],
        **metrics,
    }


def freeze(report_path, freeze_path):
    with _report_lock(freeze_path), _report_lock(report_path):
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if freeze_path.exists():
            raise ValueError("Development configuration has already been frozen")
        if (
            report["phase"] != "development"
            or not report["version"]
            or set(report["cases"]) != set(report["case_ids"])
            or any("error" in attempts[-1][-1] for attempts in report["cases"].values())
        ):
            raise ValueError("Complete all development cases before freezing")
        _save(
            freeze_path,
            {
                "configuration": report["configuration"],
                "version": report["version"],
                "development_sha256": _digest(report),
            },
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("probe", "pilot", "development", "freeze", "holdout"))
    args = parser.parse_args()
    try:
        runtime = DevelopmentRuntime.from_env()
        state = runtime.transport.usage.path.parent
        freeze_path = state / "configuration-freeze.json"
        if args.phase == "probe":
            runtime.transport.probe()
            print(runtime.transport.model, "supports generateContent in the existing project")
            return 0
        if args.phase == "freeze":
            freeze(state / "development.json", freeze_path)
            return 0
        database = Path(os.environ["EKA_DATABASE"])
        frozen = (
            json.loads(freeze_path.read_text(encoding="utf-8")) if args.phase == "holdout" else None
        )
        name = f"pilot-{runtime.transport.model}" if args.phase == "pilot" else args.phase
        report = run(runtime, database, args.phase, state / f"{name}.json", frozen=frozen)
        metrics = summary(report)
        print(json.dumps(metrics, indent=2))
        return int(
            metrics["attempted_cases"] != metrics["requested_cases"]
            or metrics["end_to_end"]["errors"] > 0
        )
    except CampaignFailure as exc:
        parser.exit(1, f"Hosted development stopped ({exc.reason}).\n")
    except IndexUnavailable, KeyError, OSError, ValueError, sqlite3.Error:
        parser.exit(1, "Development runtime, index or evaluation state is unavailable.\n")


if __name__ == "__main__":
    raise SystemExit(main())
