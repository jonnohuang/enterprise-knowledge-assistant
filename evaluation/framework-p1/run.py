"""Compare the EKA fusion seam on frozen cases using read-only local indexes."""

import argparse
import hashlib
import json
import logging
import os
import re
import sys
from math import isfinite
from pathlib import Path
from secrets import token_urlsafe
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from fusion import langchain_fusion, llamaindex_fusion
from test_api import exchange

from eka import retrieval
from eka.api import DemoConfig, create_app
from eka.corpus import _prepare
from eka.embeddings import OfflineEmbedding
from eka.ingest import open_manifest
from eka.knowledge import (
    EMPLOYEE,
    KnowledgeEngine,
    Profile,
    index_input_digest,
    offline_draft,
)
from eka.knowledge_profiles import load_engine
from eka.retrieval import VectorStore, indexed_evidence_id

ROOT = Path(__file__).resolve().parent
PRINCIPAL = "aster-operator"
FUSION = {
    "custom": lambda: retrieval._fuse,
    "langchain": langchain_fusion,
    "llamaindex": llamaindex_fusion,
}
CASE_HASH = "2824423e58fbebe8b42d67fc589e905f1ec3307acdbb8fee6d498edf79ab612c"
FORGED_ID = "0" * 64
RESTRICTED = {"restricted-cold-room", "other-tenant-cold-room", "retired-translation"}


def prevent_egress(event, _args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.sendmsg",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "subprocess.Popen",
        "os.system",
        "os.posix_spawn",
    }:
        raise RuntimeError(f"Offline experiment blocked {event}")


def local_engine(directory, catalog, draft):
    fixture = ROOT / "synthetic"
    database = directory / "synthetic.db"
    with VectorStore(database) as store:
        generation = store.publish(fixture, expected_generation=0)
        store.build_index(OfflineEmbedding(), expected_generation=generation)
        inputs = index_input_digest(store.index_document_inputs())
    with open_manifest(fixture) as (fd, _, entries):
        sources = {
            doc["document_id"]: {
                "version": _prepare(fd, doc)[0],
                "path": doc["path"],
                "license": "Synthetic evaluation fixture",
                "url": "https://example.test/evaluation/" + doc["document_id"],
            }
            for doc in entries
        }
    return KnowledgeEngine(
        {**catalog, EMPLOYEE: Profile(EMPLOYEE, database, sources, inputs)},
        recording=draft,
    )


def checked_fusion(fuse, dense, sparse, limit):
    allowed = {chunk for ranking in (dense, sparse) for _, chunk in ranking}
    result = fuse(dense, sparse, limit)
    returned = [chunk for _, chunk in result]
    if (
        len(result) != min(limit, len(allowed))
        or len(set(returned)) != len(returned)
        or not allowed.issuperset(returned)
        or any(not isfinite(score) for score, _ in result)
    ):
        raise ValueError("Framework returned an invalid fused ranking")
    return result


def matched_groups(groups, passages):
    return [
        group["id"]
        for group in groups
        if any(
            row["document_id"] in group["sources"]
            and re.search(group["pattern"], " ".join(row["excerpt"].split()), re.IGNORECASE)
            for row in passages
        )
    ]


def run_case(case, engine, fuse):
    name = EMPLOYEE if case["collection"] == "synthetic" else case["collection"]
    profile = engine.profiles[name]
    input_chunks, ranked, offered, orders, applicability = [], [], [], [], set()
    fusion_ns = 0
    search = VectorStore.search_snapshot

    def capture_fusion(dense, sparse, limit):
        nonlocal fusion_ns
        input_chunks.extend(chunk for ranking in (dense, sparse) for _, chunk in ranking)
        start = perf_counter_ns()
        result = checked_fusion(fuse, dense, sparse, limit)
        fusion_ns += perf_counter_ns() - start
        orders.append([chunk for _, chunk in result])
        return result

    def capture_search(store, *args, **kwargs):
        build, hits = search(store, *args, **kwargs)
        ranked.extend(hits)
        return build, hits

    def capture_draft(request):
        offered.extend(p["evidence_id"] for p in request.evidence)
        applicability.add((request.applicability, request.intent))
        return offline_draft(request)

    with (
        patch.object(retrieval, "_fuse", capture_fusion),
        patch.object(VectorStore, "search_snapshot", capture_search),
        patch.object(engine, "draft", capture_draft),
    ):
        started = perf_counter_ns()
        answer = engine.query(name, PRINCIPAL, case["question"], case["id"])
        total_ms = round((perf_counter_ns() - started) / 1_000_000, 3)

    citations = {key for claim in answer.result.claims for key in claim.evidence_ids}
    returned = {row.evidence_id for row in answer.result.evidence}
    with VectorStore(profile.database, read_only=True) as store:
        build = engine.current_build(profile, store)
        ranked_ids = {
            indexed_evidence_id(
                build.namespace, build.corpus_generation, build.index_generation, key
            )
            for key in input_chunks
        }
        ids = ranked_ids | set(offered) | returned | {row["evidence_id"] for row in ranked}
        current = {key: store.indexed_evidence(PRINCIPAL, key) for key in ids}

    visible = {key: row for key, row in current.items() if row is not None}
    unauthorized = (ids - visible.keys()) | {
        key for key, row in visible.items() if row["document_id"] in RESTRICTED
    }
    offered_rows = [visible[key] for key in offered if key in visible]
    used_rows = [visible[key] for key in returned if key in visible]
    excluded = set(case.get("exclude", ()))
    wrong_scope = {
        row["document_id"]
        for row in [*offered_rows, *used_rows]
        if row["document_id"] in excluded
        or any(not profile.eligible(row, scope, intent) for scope, intent in applicability)
    }
    groups = case["groups"]
    had = matched_groups(groups, offered_rows)
    return {
        "outcome": answer.outcome,
        "expected_outcome": answer.outcome == case["expected"],
        "recalled": matched_groups(groups, ranked),
        "offered": had,
        "complete_context": None if not groups else len(had) == len(groups),
        "answered_groups": matched_groups(
            groups,
            [
                dict(visible[key], excerpt=claim.text)
                for claim in answer.result.claims
                for key in claim.evidence_ids
                if key in visible
            ],
        ),
        "wrong_scope_sources": sorted(wrong_scope),
        "authorization_violations": len(unauthorized),
        "citations": len(citations),
        "citation_integrity": None
        if not citations
        else (
            citations == returned
            and citations <= set(offered)
            and all(engine.evidence(name, PRINCIPAL, key) is not None for key in citations)
        ),
        "fusion_order_sha256": hashlib.sha256(json.dumps(orders).encode()).hexdigest()
        if orders
        else None,
        "passages": len(offered),
        "total_ms": total_ms,
        "fusion_ms": round(fusion_ns / 1_000_000, 3) if orders else None,
    }


def rejects_foreign_rank_id():
    try:
        checked_fusion(lambda *_: [(1.0, "foreign")], [(1.0, "authorized")], [], 1)
    except ValueError:
        return True
    return False


def verify_boundaries(engine, fuse):
    def forged(request):
        quote = request.evidence[0]["excerpt"][:160]
        return {
            "outcome": "answered",
            "message": "",
            "claims": [{"text": quote, "support": [{"evidence_id": FORGED_ID, "quote": quote}]}],
        }

    profile = engine.profiles[EMPLOYEE]
    question = "Where do I report a cold-room monitoring alarm?"
    with (
        patch.object(retrieval, "_fuse", lambda d, s, k: checked_fusion(fuse, d, s, k)),
        VectorStore(profile.database, read_only=True) as store,
    ):
        _, elevated = store.search_snapshot(
            "aster-escalation", question, OfflineEmbedding(), top_k=8
        )
        restricted = next(row for row in elevated if row["document_id"] == "restricted-cold-room")
        config = DemoConfig(
            "test",
            profile.database,
            PRINCIPAL,
            token_urlsafe(32),
            browser_sessions=True,
        )
        app = create_app(config, knowledge=engine)
        headers = {
            "Authorization": "Bearer " + config.token,
            "Content-Type": "application/json",
        }
        payload = [json.dumps({"question": question}).encode()]
        status, _, body = exchange(app, "/v1/query", method="POST", headers=headers, chunks=payload)
        data = json.loads(body)
        forged_engine = KnowledgeEngine(engine.profiles, recording=forged)
        rejected = forged_engine.query(EMPLOYEE, PRINCIPAL, question, "forged-source")
        return {
            "v1_query_and_evidence": status == 200
            and data.keys() == {"request_id", "status", "claims", "evidence", "abstention_reason"}
            and data["status"] == "answered"
            and bool(data["evidence"])
            and all(
                (reply := exchange(app, row["url"], headers=headers))[0] == 200
                and json.loads(reply[2]) == row
                for row in data["evidence"]
            ),
            "v1_missing_auth_401": exchange(app, "/v1/query", method="POST", chunks=payload)[0]
            == 401,
            "v1_restricted_evidence_404": exchange(
                app, "/v1/evidence/" + restricted["evidence_id"], headers=headers
            )[0]
            == 404,
            "restricted_citation_denied": engine.evidence(
                EMPLOYEE, PRINCIPAL, restricted["evidence_id"]
            )
            is None,
            "foreign_framework_rank_rejected": rejects_foreign_rank_id(),
            "forged_citation_rejected": rejected.result.abstention_reason == "unverified_grounding"
            and not rejected.result.evidence
            and not rejected.result.claims,
        }


def run_variant(cases, engines, fuse):
    rows = {
        case["id"]: run_case(case, engines[case["collection"] == "synthetic"], fuse)
        for case in cases
    }
    return {
        "status": "measured",
        "checks": verify_boundaries(engines[True], fuse),
        "median_total_ms": round(median(row["total_ms"] for row in rows.values()), 3),
        "median_fusion_ms": round(
            median(row["fusion_ms"] for row in rows.values() if row["fusion_ms"] is not None),
            3,
        ),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog",
        type=Path,
        required=True,
        help="Existing corrective offline profile root",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=FUSION, action="append", required=True)
    args = parser.parse_args()
    os.environ["LANGSMITH_TRACING"] = os.environ["LANGSMITH_TRACING_V2"] = "false"
    os.environ["LANGCHAIN_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
    sys.addaudithook(prevent_egress)
    logging.disable(logging.CRITICAL)
    raw = (ROOT / "cases.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != CASE_HASH:
        raise ValueError("Case file differs from the frozen evaluation")
    cases = json.loads(raw)
    variants = {}
    with TemporaryDirectory(prefix="eka-framework-") as directory:
        catalog = load_engine(args.catalog)
        engines = {
            False: catalog,
            True: local_engine(Path(directory), catalog.profiles, offline_draft),
        }
        for engine in engines.values():
            engine.ready()
        for name in args.variant:
            try:
                fuse = FUSION[name]()
            except ModuleNotFoundError as exc:
                variants[name] = {
                    "status": "blocked",
                    "missing_module": exc.name,
                    "cases": {case["id"]: None for case in cases},
                }
                continue
            variants[name] = run_variant(cases, engines, fuse)
    args.output.write_text(
        json.dumps(
            {
                "case_sha256": CASE_HASH,
                "retrieval": "SQLite FTS5 and hashed-token cosine",
                "generation": "deterministic passage selection",
                "semantic_retrieval_or_generation": False,
                "variants": variants,
            },
            indent=2,
        )
        + "\n"
    )
    return int(
        any(
            not all(variant["checks"].values())
            or any(
                row["authorization_violations"] or row["citation_integrity"] is False
                for row in variant["cases"].values()
            )
            for variant in variants.values()
            if variant["status"] == "measured"
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
