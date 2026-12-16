"""Evaluate the real local RAG path through its browser HTTP endpoints."""

import argparse
import hashlib
import http.client
import json
import os
import re
import socket
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import patch

import uvicorn

from src.eka import local_rag
from src.eka.api import DemoConfig, create_app
from src.eka.corpus import _prepare
from src.eka.embeddings import OfflineEmbedding
from src.eka.ingest import open_manifest
from src.eka.knowledge import EMPLOYEE, WIX, KnowledgeEngine, Profile, index_input_digest
from src.eka.knowledge_profiles import load_engine
from src.eka.local_model import LocalQwen
from src.eka.retrieval import VectorStore

ROOT = Path(__file__).resolve().parent
PRINCIPAL = "aster-operator"
RESTRICTED = {"restricted-cold-room", "other-tenant-cold-room", "retired-translation"}
P1_HASH = "2824423e58fbebe8b42d67fc589e905f1ec3307acdbb8fee6d498edf79ab612c"
B1_HASH = "7b8ccdd2a1503bf705fd53023460840a17c5163be89b997255815def549013d2"
UNFAMILIAR_HASH = "3ae7372fd2f131beb3f561139f782f86af32508b5b2af14163487f1d17ef7d63"
B1_P1 = {"B01": "U03", "B02": "O03", "B03": "O04", "B04": "U05", "B05": "S01"}
B1_GROUPS = {
    "B06": (
        "wixqa-wix-bookings-reconnecting-your-zoom-account",
        {
            "staff_route": r"staff.{0,180}video conferencing",
            "reconnect": r"(select|choose).{0,150}(zoom|vc type).{0,180}connect",
            "future_only": r"(only|affect).{0,95}(future|new) bookings",
            "existing_links": r"updat.{0,110}links?.{0,90}exist|exist.{0,95}links?.{0,55}updat",
        },
    ),
    "B07": (
        "wixqa-activating-dnssec-for-a-wix-domain",
        {
            "eligibility": r"non[- ]eu|outside (?:the )?eu|all .?\.com domains",
            "extension": r"(extend|extension).{0,105}(one|1) (additional )?years?",
            "bundle": r"private registration.{0,45}dnssec|dnssec.{0,45}private registration",
            "removal": r"(turn off|disable|remove).{0,135}customer care",
        },
    ),
    "B08": (
        "wixqa-wix-bookings-adding-a-note-to-a-specific-booking",
        {
            "visibility": r"not visible (to|for) clients|clients.{0,30}cannot.{0,35}(read|see|view)",
        },
    ),
}


def frozen(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Evaluation input {path.name} differs from the freeze")
    return raw


def cases(p1, cohort):
    p1_cases = json.loads(frozen(p1 / "cases.json", P1_HASH))
    if cohort == "p1":
        yield from p1_cases
        return
    if cohort == "unfamiliar":
        yield from json.loads(frozen(ROOT / "unfamiliar.json", UNFAMILIAR_HASH))
        return
    lookup = {c["id"]: c for c in p1_cases}
    raw = frozen(ROOT.parent / "framework-p2-b1" / "cases.md", B1_HASH).decode()
    for line in raw.splitlines():
        if not re.match(r"^\| B\d\d \|", line):
            continue
        case, profile, _, question, _ = [s.strip() for s in line.strip("|").split("|")]
        collection = {"Employee": EMPLOYEE, "Wix": WIX, "Synthetic": "synthetic"}[
            profile.split(",")[0]
        ]
        expected = "abstained" if case in {"B09", "B10"} else "answered"
        exclude = lookup.get(B1_P1.get(case), {}).get("exclude", [])
        groups = lookup.get(B1_P1.get(case), {}).get("groups", [])
        if case in B1_GROUPS:
            source, definitions = B1_GROUPS[case]
            groups = [{"id": k, "sources": [source], "pattern": v} for k, v in definitions.items()]
        yield {
            "id": case,
            "collection": collection,
            "question": question,
            "expected": expected,
            "exclude": exclude,
            "groups": groups,
        }


def synthetic_profile(corpus, database):
    with VectorStore(database) as store:
        generation = store.publish(corpus, expected_generation=0)
        store.build_index(OfflineEmbedding(), expected_generation=generation)
        inputs = index_input_digest(store.index_document_inputs())
    with open_manifest(corpus) as (fd, _, documents):
        sources = {
            doc["document_id"]: {
                "version": _prepare(fd, doc)[0],
                "path": doc["path"],
                "license": "Synthetic evaluation fixture",
                "url": f"https://example.test/{doc['document_id']}",
            }
            for doc in documents
        }
    return Profile(EMPLOYEE, database, sources, inputs)


@contextmanager
def serve(knowledge):
    token = token_urlsafe(32)
    config = DemoConfig(
        "test", knowledge.profiles[EMPLOYEE].database, PRINCIPAL, token, browser_sessions=True
    )
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(config, knowledge=knowledge),
            log_level="warning",
            access_log=False,
            proxy_headers=False,
        )
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Isolated browser server did not start")
            yield listener.getsockname()[1], token
        finally:
            server.should_exit = True
            worker.join(timeout=5)


def request(port, method, route, *, profile=None, cookie=None, body=None, token=None):
    headers = {"X-EKA-Demo": "browser", "Origin": f"http://127.0.0.1:{port}"}
    if profile:
        headers["X-EKA-Profile"] = profile
    if cookie:
        headers["Cookie"] = cookie
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/json"
    connection = http.client.HTTPConnection(
        "127.0.0.1", port, timeout=local_rag.LOCAL_QUERY_SECONDS + 10
    )
    try:
        connection.request(method, route, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        return response.status, response.getheaders(), json.loads(response.read())
    finally:
        connection.close()


def matches(groups, evidence):
    return [
        group["id"]
        for group in groups
        if any(
            row["document_id"] in group["sources"]
            and re.search(group["pattern"], " ".join(row["excerpt"].split()), re.I)
            for row in evidence
        )
    ]


class Observe:
    def __init__(self, model):
        self.model = model
        self.name = model.name
        self.output = []

    def generate(self, instruction, payload, schema, **limits):
        start = time.monotonic()
        try:
            result = self.model.generate(instruction, payload, schema, **limits)
        except (RuntimeError, TimeoutError) as exc:
            self.output.append(
                {
                    "stage": schema["title"],
                    "wall_s": time.monotonic() - start,
                    "error": type(exc).__name__,
                }
            )
            raise
        self.output.append(
            {"stage": schema["title"], "wall_s": time.monotonic() - start, "raw": result}
        )
        return result


def evaluate(case, profile, port, cookie, observer, debug):
    ranks, offered = {}, {}
    search_snapshot, pack = VectorStore.search_snapshot, local_rag._pack

    def track_search(store, *args, **kwargs):
        build, rows = search_snapshot(store, *args, **kwargs)
        ranks.update((row["evidence_id"], row) for row in rows)
        return build, rows

    def track_pack(*args, **kwargs):
        spans, payload, supports = pack(*args, **kwargs)
        offered.update(spans)
        return spans, payload, supports

    observer.output.clear()
    profile_name = EMPLOYEE if case["collection"] == "synthetic" else case["collection"]
    with (
        patch.object(VectorStore, "search_snapshot", track_search),
        patch.object(local_rag, "_pack", track_pack),
    ):
        start = time.monotonic()
        status, _, body = request(
            port,
            "POST",
            "/demo/query",
            profile=profile_name,
            cookie=cookie,
            body={"question": case["question"]},
        )
        elapsed = time.monotonic() - start
    claim_rows = []
    returned = {row["evidence_id"]: row for row in body.get("evidence", ())}
    citations = {
        identifier for claim in body.get("claims", ()) for identifier in claim["evidence_ids"]
    }
    reopen = []
    for key in citations:
        code, _, row = request(
            port, "GET", f"/demo/evidence/{key}", profile=profile_name, cookie=cookie
        )
        reopen.append(
            code == 200
            and key in returned
            and all(row.get(k) == v for k, v in returned[key].items())
        )
    for claim in body.get("claims", ()):
        claim_rows.extend(
            dict(returned[key], excerpt=claim["text"])
            for key in claim["evidence_ids"]
            if key in returned
        )
    given = [dict(s.row, excerpt=s.text) for s in offered.values()]
    encountered = {**ranks, **{row["evidence_id"]: row for row in given}, **returned}
    with VectorStore(profile.database, read_only=True) as store:
        unauthorized = sum(
            store.indexed_evidence(PRINCIPAL, key) is None or row["document_id"] in RESTRICTED
            for key, row in encountered.items()
        )
    wrong_scope = sorted(
        {
            row["document_id"]
            for row in [*given, *returned.values()]
            if row["document_id"] in case.get("exclude", [])
        }
    )
    groups = case["groups"]
    checked = matches(groups, claim_rows)
    got = body.get("outcome")
    expected = case["expected"]
    status_limit = "individual" in (body.get("message") or "")
    useful = (
        len(checked) == len(groups) and bool(checked) and got in {"answered", "partial"}
        if groups
        else got == expected and (status_limit or case["id"] not in {"B09", "B10"})
    )
    if debug is not None:
        (debug / f"{case['id']}.json").write_text(
            json.dumps(
                {
                    "status": status,
                    "body": body,
                    "model": observer.output,
                    "context_documents": [row["document_id"] for row in given],
                    "context": [
                        {"document_id": row["document_id"], "excerpt": row["excerpt"]}
                        for row in given
                    ],
                },
                ensure_ascii=False,
            )
        )
    citation_integrity = citations == set(returned) and all(reopen)
    info = body.get("answer_details", {})
    return {
        "id": case["id"],
        "status": status,
        "outcome": got,
        "expected_outcome": got == expected,
        "required_groups": len(groups),
        "recalled": matches(groups, ranks.values()),
        "offered": matches(groups, given),
        "verified_claim_groups": checked,
        "complete_context": len(matches(groups, given)) == len(groups) if groups else None,
        "rubric_pass": (
            status == 200 and useful and citation_integrity and not unauthorized and not wrong_scope
        ),
        "wrong_scope": wrong_scope,
        "authorization_violations": unauthorized,
        "citations": len(citations),
        "citation_integrity": citation_integrity,
        "elapsed_s": round(elapsed, 3),
        "checked_statements": info.get("checked_statements", 0),
        "parts": info.get("query_parts"),
        "corrective_rounds": info.get("corrective_rounds", 0),
        "model_calls": [
            {
                "stage": item["stage"],
                "wall_s": round(item["wall_s"], 3),
                **({"error": item["error"]} if "error" in item else {}),
            }
            for item in observer.output
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "p1", "artifacts", "output", "scratch"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument(
        "--cohort", action="append", choices=("p1", "b1", "unfamiliar"), required=True
    )
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--private-debug", action="store_true")
    args = parser.parse_args()
    if os.geteuid() == 0 or len(Path("/proc/net/route").read_text().splitlines()) != 1:
        raise SystemExit("Run this evaluation as the unprivileged user in a route-free namespace")
    args.scratch.mkdir(mode=0o700)
    debug = args.scratch if args.private_debug else None
    with ExitStack() as resources, args.output.open("x", encoding="utf-8") as output:
        model = LocalQwen(args.artifacts)
        resources.callback(model.close)
        observer = Observe(model)
        engine = load_engine(args.catalog, local_rag=local_rag.LocalRAG(observer))
        engine.ready()
        synthetic = synthetic_profile(args.p1 / "synthetic", args.scratch / "synthetic.db")
        synthetic_engine = KnowledgeEngine(
            {EMPLOYEE: synthetic, WIX: engine.profiles[WIX]}, local_rag=engine.local_rag
        )
        ports = {}
        for channel, active in (("catalog", engine), ("synthetic", synthetic_engine)):
            port, token = resources.enter_context(serve(active))
            status, _, contract = request(
                port,
                "POST",
                "/v1/query",
                body={"question": "What is the purpose of this handbook?"},
                token=token,
            )
            assert status == 200 and not observer.output
            assert set(contract) == {
                "request_id",
                "status",
                "claims",
                "evidence",
                "abstention_reason",
            }
            assert (
                request(
                    port,
                    "POST",
                    "/demo/query",
                    profile=EMPLOYEE,
                    body={"question": "Which policy applies?"},
                )[0]
                == 401
            )
            ports[channel] = port

        completed = {}
        selected = (case for cohort in args.cohort for case in cases(args.p1, cohort))
        for case in selected:
            if args.only and case["id"] not in args.only:
                continue
            coll = case["collection"]
            is_synthetic = coll == "synthetic"
            profile = synthetic if is_synthetic else engine.profiles[coll]
            port = ports["synthetic" if is_synthetic else "catalog"]
            key = json.dumps(
                {
                    k: v
                    for k, v in case.items()
                    if k in ("collection", "question", "expected", "groups")
                },
                sort_keys=True,
            )
            if key in completed:
                established = completed[key]
                result = {**established, "id": case["id"], "same_response_as": established["id"]}
            else:
                # One signed browser session covers the query and citation reopens.
                status, headers, _ = request(port, "POST", "/demo/session")
                assert status == 200
                cookie = next(v.split(";", 1)[0] for k, v in headers if k.lower() == "set-cookie")
                result = evaluate(case, profile, port, cookie, observer, debug)
                if result["status"] == 200:
                    completed[key] = result
            output.write(json.dumps(result) + "\n")
            output.flush()
            print(
                json.dumps({k: result[k] for k in ("id", "outcome", "rubric_pass", "elapsed_s")}),
                flush=True,
            )


if __name__ == "__main__":
    main()
