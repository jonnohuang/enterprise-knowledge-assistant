"""Gemini retrieval-only use of the existing EKA standing development allowance."""

import json
import os
import shutil
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns

from .campaign import PROFILE, CampaignEmbedding
from .corpus import _prepare, _principal_params
from .development import PACIFIC, DevelopmentTransport
from .egress import CampaignFailure, EgressDenied, SyntheticEgressPolicy, dispatch_guard
from .embeddings import DocumentEmbeddingInput
from .evaluate_development import _report_lock
from .evaluate_retrieval import FIXTURES, load_fixtures
from .evaluate_semantic_retrieval import benchmark, report_header, select_cases
from .evaluation_status import completion
from .hosted import HostedFailure, provider_deadline
from .ingest import canonical_json, open_manifest
from .retrieval import IndexUnavailable, VectorStore

APPROVAL = "EAEP-2026-12-10-EKA-DEV-STANDING-R1"
APPROVED_DIGEST = "bebb9e2637627955541826e0e2b32a7478cc273a732d6a6f341b3338c63d27dc"
LEDGER_NAME = "development-usage.sqlite3"
DAILY_LIMIT = 280


def _approved_query(case):
    return case["principal"], case["firmware"], case["question"]


def _can_read(case, entry):
    principal = _principal_params(case["principal"])
    visibility = entry["visibility"]
    return (
        principal["tenant"] == entry["tenant_id"]
        and (not entry["firmware"] or case["firmware"] in entry["firmware"])
        and (
            visibility["scope"] == "tenant"
            or not set(visibility["groups"]).isdisjoint(json.loads(principal["groups"]))
        )
    )


@contextmanager
def _dispatch(guard):
    guard_token = dispatch_guard.set(guard)
    time_token = provider_deadline.set(monotonic() + 120)
    try:
        yield
    finally:
        provider_deadline.reset(time_token)
        dispatch_guard.reset(guard_token)


class FixtureApprovals:
    """Exact provenance and query permissions from the reviewed fixture bytes."""

    def __init__(self, corpus, cases):
        with open_manifest(corpus) as (descriptor, revision, entries):
            eligible = [
                entry
                for entry in entries
                if entry["state"] == "active" and any(_can_read(case, entry) for case in cases)
            ]
            self.documents = frozenset(
                DocumentEmbeddingInput(
                    chunk["chunk_id"], canonical_json(entry["visibility"]), chunk["text"]
                )
                for entry in eligible
                for chunk in _prepare(descriptor, entry)[3]
            )
        self.excluded_active_documents = sum(entry["state"] == "active" for entry in entries) - len(
            eligible
        )
        # Keep superseded records in the experimental corpus for lifecycle checks.
        # Active bodies outside every approved case's scope never enter its hosted index.
        (corpus / "manifest.json").write_text(
            canonical_json(
                {
                    "revision": revision,
                    "documents": [entry for entry in entries if entry["state"] != "active"]
                    + eligible,
                }
            ),
            encoding="utf-8",
        )
        self._document_policy = SyntheticEgressPolicy(documents=self.documents)
        self._cases = frozenset(map(_approved_query, cases))
        self._question_policy = ContextVar("retrieval_experiment_question", default=None)

    def check_documents(self, documents):
        try:
            self._document_policy.check_documents(documents)
        except EgressDenied:
            raise CampaignFailure("egress_denied") from None

    def check_question(self, texts):
        approved = self._question_policy.get()
        if approved is None:
            raise CampaignFailure("forbidden")
        try:
            approved.check_question(texts)
        except EgressDenied:
            raise CampaignFailure("egress_denied") from None

    def check_generation(self, _request):
        raise CampaignFailure("forbidden")

    def verify_documents(self, store):
        if store.index_document_inputs() != self.documents:
            raise CampaignFailure("security")

    @contextmanager
    def scope(self, store, case, embedding):
        if _approved_query(case) not in self._cases:
            raise CampaignFailure("forbidden")
        build = store.current_build(embedding)
        self.verify_documents(store)

        def guard():
            if store.current_build(embedding) != build:
                raise IndexUnavailable("Experimental build changed")

        token = self._question_policy.set(
            SyntheticEgressPolicy(questions=frozenset({case["question"]}))
        )
        try:
            with _dispatch(guard):
                yield
                guard()
        finally:
            self._question_policy.reset(token)


def _private(path, mode):
    if (
        path.is_symlink()
        or path.stat().st_uid != os.getuid()
        or S_IMODE(path.stat().st_mode) != mode
    ):
        raise CampaignFailure("security")


def _remaining(ledger, limit):
    _private(ledger, 0o600)
    day = datetime.now(PACIFIC).date().isoformat()
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        used = db.execute(
            "SELECT COUNT(*) FROM development_attempt WHERE day = ?", (day,)
        ).fetchone()[0]
    return {
        "day_pacific": day,
        "used": used,
        "daily_limit": limit,
        "remaining": max(0, limit - used),
    }


def _usage_report(ledger, reservations):
    _private(ledger, 0o600)
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            """SELECT outcome, input_tokens, elapsed_ms FROM development_attempt
               WHERE id IN (SELECT value FROM json_each(?))""",
            (json.dumps(reservations),),
        ).fetchall()
    return {
        "provider_attempts": len(reservations),
        "attempt_outcomes": dict(Counter(row[0] for row in rows)),
        "attempt_elapsed_ms": sum(row[2] for row in rows if row[2] is not None),
        "reported_input_tokens": sum(row[1] for row in rows if row[1] is not None),
        "attempts_with_input_token_reporting": sum(row[1] is not None for row in rows),
    }


def _index_ready(database, profile, approvals):
    if not database.exists() and not database.is_symlink():
        return False
    _private(database, 0o600)
    if database.stat().st_size == 0:
        return False
    key = canonical_json(asdict(profile))
    with VectorStore(database, read_only=True) as store:
        try:
            build = store._current_build(key)
        except IndexUnavailable:
            return False
        approvals.verify_documents(store)
        return store._current_build(key) == build


def _build(database, corpus, embedding, approvals):
    descriptor = os.open(database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(descriptor)
    _private(database, 0o600)
    with VectorStore(database) as store:
        generation = store.generation or store.publish(corpus, expected_generation=0)
        approvals.verify_documents(store)

        def guard():
            if store.generation != generation:
                raise IndexUnavailable("Experimental corpus changed")

        with _dispatch(guard):
            store.build_index(embedding, expected_generation=generation)


def hosted(split):
    try:
        return _run_hosted(split)
    except CampaignFailure as exc:
        planned = 6 if split == "pilot" else 12
        return {
            **report_header(None, PROFILE, split),
            "authorization": APPROVAL,
            "planned_cases": planned,
            "stop_reason": exc.reason,
            "execution": completion(planned, 0, reason=exc.reason),
            "provider_attempts": 0,
        }


def _run_hosted(split):
    # Other paths may belong to historical campaigns or BYOK demo quotas.
    shared = Path.home() / ".local/share/eka/eka23-development"
    _private(shared, 0o700)
    experiment = shared / "retrieval-r1-semantic"
    ledger = shared / LEDGER_NAME
    limit = int(os.environ.get("EKA_DAILY_ATTEMPTS", str(DAILY_LIMIT)))
    if not 1 <= limit <= DAILY_LIMIT:
        raise ValueError("Invalid standing development daily allowance")

    with TemporaryDirectory() as directory:
        staged = shutil.copytree(FIXTURES, Path(directory) / "fixtures")
        try:
            digest, fixtures = load_fixtures(staged)
        except ValueError:
            digest = None
        if digest != APPROVED_DIGEST:
            planned = 6 if split == "pilot" else 12
            return {
                **report_header(digest, PROFILE, split),
                "authorization": APPROVAL,
                "planned_cases": planned,
                "stop_reason": "forbidden",
                "execution": completion(planned, 0, reason="forbidden"),
                "provider_attempts": 0,
            }
        approvals = FixtureApprovals(staged / "corpus", fixtures)
        cases = select_cases(fixtures, split)
        report = {
            **report_header(digest, PROFILE, split),
            "authorization": APPROVAL,
            "approved_document_chunks": len(approvals.documents),
            "excluded_active_documents": approvals.excluded_active_documents,
            "planned_cases": len(cases),
        }
        database = experiment / "index.db"
        reservations = []
        if experiment.exists() or experiment.is_symlink():
            _private(experiment, 0o700)
        try:
            ready = _index_ready(database, PROFILE, approvals)
        except CampaignFailure as exc:
            return {
                **report,
                "stop_reason": exc.reason,
                "execution": completion(len(cases), 0, reason=exc.reason),
                "provider_attempts": 0,
            }
        minimum = len(cases) + (0 if ready else len(approvals.documents))
        quota = _remaining(ledger, limit)
        report.update(quota_before=quota, minimum_attempts=minimum)
        if split == "remaining" and not ready:
            return {
                **report,
                "stop_reason": "pilot_index_required",
                "provider_attempts": 0,
                "execution": completion(len(cases), 0, reason="pilot_index_required"),
            }
        if minimum > quota["remaining"]:
            return {
                **report,
                "stop_reason": "insufficient_daily_allowance",
                "provider_attempts": 0,
                "execution": completion(len(cases), 0, reason="insufficient_daily_allowance"),
            }

        experiment.mkdir(mode=0o700, exist_ok=True)
        _private(experiment, 0o700)
        with _report_lock(experiment / "run.json"):
            transport = DevelopmentTransport.from_env(
                existing_state=shared,
                allow_document_embeddings=True,
                on_reservation=reservations.append,
            )
            embedding = CampaignEmbedding(transport, approvals, transport.embedding_profile)
            try:
                start = perf_counter_ns()
                if not _index_ready(database, embedding.profile, approvals):
                    _build(database, staged / "corpus", embedding, approvals)
                report["index_prepare_ms"] = round((perf_counter_ns() - start) / 1_000_000, 3)
                report.update(
                    benchmark(
                        database,
                        embedding,
                        cases,
                        scope=lambda store, case: approvals.scope(store, case, embedding),
                    )
                )
            except (CampaignFailure, HostedFailure) as exc:
                report["stop_reason"] = exc.reason
                report["execution"] = completion(len(cases), 0, reason=exc.reason)
            except IndexUnavailable:
                report["stop_reason"] = "index"
                report["execution"] = completion(len(cases), 0, reason="index")
            try:
                report.update(_usage_report(ledger, reservations))
                report["quota_after"] = _remaining(ledger, limit)
            except CampaignFailure as exc:
                stop = {
                    "category": "security",
                    "reason": exc.reason,
                    "stage": "accounting",
                    "case": None,
                }
                report.update(
                    provider_attempts=len(reservations),
                    stop_reason=exc.reason,
                    accounting_stop=stop,
                )
                execution = report["execution"]
                execution["security_stops"] += 1
                if execution["stop"] is None:
                    execution["stop"] = stop
    return report
