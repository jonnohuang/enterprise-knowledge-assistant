"""Rights gating, exact snapshots, retrieval and the independent HTTP client."""

import hashlib
import json
from pathlib import Path

import pytest
from test_api import exchange
from test_portfolio_http_v1 import exchange as http
from test_portfolio_http_v1 import server

from eka import portfolio_scale, source_inventory
from eka.api import DemoConfig, create_app
from eka.embeddings import OfflineEmbedding
from eka.evaluate_scale import (
    SEED_CASES,
    _synthetic_questions,
    build_scale_fixture,
    evaluate,
    load_cases,
)
from eka.generation import GenerationInput
from eka.portfolio_demo import CORPUS, verify_selected_passages
from eka.portfolio_scale import ROLE, ScaleRelease, _normalize, build_release
from eka.portfolio_scale_live import LiveCatalog, prepare_hosted_release
from eka.retrieval import IndexUnavailable, VectorStore

REVIEW = Path("data/portfolio-scale/seed-review.json")
QUESTION = "Which provider controls the DNS with Wix name servers versus pointing?"
TOKEN = "x" * 32


@pytest.fixture
def seed(tmp_path):
    destination = tmp_path / "baseline"
    build_release(REVIEW, CORPUS, destination)
    return ScaleRelease(destination)


class RecordingEmbedding(OfflineEmbedding):
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.extend(texts)
        return super().embed(texts)


def write_review(tmp_path, records):
    review = tmp_path / "edited-review.json"
    review.write_text(
        json.dumps({"version": 1, "review": "Disposable test review", "records": records})
    )
    return review


def test_seed_has_independent_questions_and_local_scope_only(seed):
    assert len(seed.records) == 12
    assert len(seed.scenarios) == 2 and all(scenario["questions"] for scenario in seed.scenarios)
    assert seed.scope.in_scope("Which DNS host is responsible for Wix pointing records?")
    assert seed.scope.in_scope("Where is the logging configuration for IBM Atlas?")
    assert not seed.scope.in_scope(
        "Which DNS host is responsible for Wix pointing records? What is the capital of France?"
    )
    assert not seed.outbound_scope.in_scope(QUESTION)
    assert seed.embedding_plan()["candidate_outbound_embeddings"] == 0
    result = evaluate(seed, load_cases(SEED_CASES, seed))
    assert (result["matched_answers"], result["answerable"], result["recall_at_5"]["sparse"]) == (
        10,
        5,
        1.0,
    )


def test_holdout_excludes_guides_and_can_report_unsupported_only(seed, tmp_path):
    path = tmp_path / "holdout.json"
    case = {
        "id": "unsupported",
        "question": "Does DNS pointing promise zero downtime?",
        "expected": [],
    }
    path.write_text(json.dumps([case]))
    assert set(evaluate(seed, load_cases(path, seed))["recall_at_5"].values()) == {None}
    guided = seed.scenarios[0]["questions"][0]["question"]
    path.write_text(json.dumps([{**case, "question": guided}]))
    with pytest.raises(ValueError, match="independent evaluation case"):
        load_cases(path, seed)


def test_public_release_requires_pinned_review_and_scans_even_hash_matching_bodies(seed, tmp_path):
    row = dict(seed.records[0])
    source = tmp_path / "approved-input"
    source.mkdir()
    row["path"] = "data.md"
    body = "Patient identifier: " + "ZZ-" + "119084"
    (source / row["path"]).write_text(body)
    row["sha256"] = hashlib.sha256(_normalize(body).encode()).hexdigest()
    with pytest.raises(ValueError, match="safety verification"):
        build_release(write_review(tmp_path, [row]), source, tmp_path / "forbidden")
    assert not (tmp_path / "forbidden").exists()
    row["revision"] = "unverified"
    with pytest.raises(ValueError, match="metadata"):
        build_release(write_review(tmp_path, [row]), source, tmp_path / "unverified")


def test_incremental_reuse_is_exact_and_omitted_documents_are_unavailable(tmp_path, monkeypatch):
    source = tmp_path / "docs"
    source.mkdir()
    base = json.loads(REVIEW.read_text())["records"][:2]
    for row in base:
        (source / row["path"]).write_bytes((CORPUS / row["path"]).read_bytes())
    provider = RecordingEmbedding()
    monkeypatch.setattr(portfolio_scale, "OfflineEmbedding", lambda: provider)
    original = tmp_path / "one"
    build_release(write_review(tmp_path, base), source, original)
    assert len(provider.calls) == 2
    next_bundle = tmp_path / "two"
    kept = {**base[0], "title": "Reviewed DNS propagation note"}
    provider.calls.clear()
    build_release(write_review(tmp_path, [kept]), source, next_bundle, reuse=original)
    assert provider.calls == []
    with VectorStore(next_bundle / "index.db", read_only=True) as store:
        assert len(store.index_document_inputs()) == 1
        with pytest.raises(IndexUnavailable):
            ScaleRelease(original).verify_index(store, provider)
    with pytest.raises(ValueError, match="fresh versioned"):
        build_release(write_review(tmp_path, [kept]), source, next_bundle)


def test_duplicate_source_and_duplicate_body_never_publish(tmp_path):
    source = tmp_path / "docs"
    source.mkdir()
    row = json.loads(REVIEW.read_text())["records"][0]
    (source / row["path"]).write_bytes((CORPUS / row["path"]).read_bytes())
    other = {
        **row,
        "document_id": "test-second-note",
        "path": "other.md",
        "source_id": "reviewed-other-note.md",
        "source_url": "https://support.wix.com/en/article/reviewed-other-note",
    }
    (source / "other.md").write_bytes((CORPUS / row["path"]).read_bytes())
    for records, message in [([row, row], "source identity"), ([row, other], "document body")]:
        with pytest.raises(ValueError, match=message):
            build_release(write_review(tmp_path, records), source, tmp_path / "candidate")
        assert not (tmp_path / "candidate").exists()


def test_scale_fixture_runs_at_501_without_outbound_eligibility_or_private_answer(tmp_path):
    release = build_scale_fixture(tmp_path)
    result = evaluate(release, _synthetic_questions())
    assert result["documents"] == 501 and result["chunks"] == 1002
    assert result["matched_answers"] == 15
    assert result["recall_at_5"]["sparse"] == 1.0
    assert release.embedding_plan()["candidate_outbound_embeddings"] == 0
    with VectorStore(release.root / "index.db", read_only=True) as store:
        profile = OfflineEmbedding()
        question = _synthetic_questions()[-1]["question"]
        admitted = store.search("aster-escalation", question, profile, strategy="sparse")
        assert admitted[0]["document_id"] == "atlas-0901"
        assert store.indexed_evidence(ROLE, admitted[0]["evidence_id"]) is None
        assert store.indexed_evidence("partner-operator", admitted[0]["evidence_id"]) is None


def test_outbound_plan_and_scope_bind_only_provider_reviewed_source(tmp_path):
    record = json.loads(REVIEW.read_text())["records"][0]
    target = tmp_path / "preview"
    recorded = {**record, "provider_review": "Synthetic pending operator review reference"}
    result = build_release(write_review(tmp_path, [recorded]), CORPUS, target)
    release = ScaleRelease(target)
    assert result["candidate_outbound_embeddings"] == 1
    assert result["embedding_reservation_usd"] > 0
    assert release.outbound_scope.in_scope("How long does Wix DNS propagation take?")
    assert not release.outbound_scope.in_scope("How can I fix IBM Atlas logging configuration?")
    assert result["external_dispatch"] == "requires a separately bound campaign allowance"


def test_portfolio_scale_loopback_keeps_v1_and_offline_provider(seed):
    database = seed.root / "index.db"
    with server(database, ROLE, release=seed.root) as (origin, token):
        assert http(origin, "/v1/query", payload={"question": QUESTION})[0] == 401
        status, result = http(origin, "/v1/query", token, {"question": QUESTION})
        assert status == 200 and result["status"] == "answered"
        assert {row["document_id"] for row in result["evidence"]} == {
            "wix-nameservers",
            "wix-pointing",
        }
        for citation in result["evidence"]:
            assert "original_source" not in citation
            assert http(origin, citation["url"], token) == (200, citation)
    config = DemoConfig("test", database, ROLE, TOKEN, portfolio=True, portfolio_release=seed.root)
    with pytest.raises(ValueError, match="Cloud ingress"):
        create_app(config, cloud_host="eka-123456789.us-central1.run.app")
    with pytest.raises(ValueError):
        DemoConfig(
            "test",
            database,
            ROLE,
            TOKEN,
            provider="gemini-portfolio-r3",
            portfolio_release=seed.root,
        )


def test_scale_readiness_exposes_only_content_bound_to_the_release(seed):
    config = DemoConfig(
        "test", seed.root / "index.db", ROLE, TOKEN, portfolio=True, portfolio_release=seed.root
    )
    app = create_app(config)
    assert exchange(app, "/readyz")[0] == 200
    assert exchange(app, "/demo/samples")[0] == 200


def test_inventory_checks_pin_and_emits_only_safe_metadata(tmp_path, monkeypatch):
    row = {"path": "verify-dns-settings.md", "type": "blob", "mode": "100644", "sha": "a" * 40}
    packed = f"100644 {row['path']}\0".encode() + bytes.fromhex(row["sha"])
    pin = source_inventory.object_sha("tree", packed)
    monkeypatch.setattr(source_inventory, "WIX_TREE", pin)
    tree = tmp_path / "tree.json"
    tree.write_text(json.dumps({"sha": pin, "truncated": False, "tree": [row]}))
    blob = json.dumps(
        [
            {
                "question": "Example private text is outside the output",
                "contexts": [{"filename": "swg12345678.txt", "text": "IBM Atlas synthetic source"}],
            },
        ]
    ).encode()
    train = tmp_path / "train.json"
    train.write_bytes(blob)
    monkeypatch.setattr(source_inventory, "TECH_BLOB", source_inventory.object_sha("blob", blob))
    result = source_inventory.inventory(tree, train)
    assert set(result["datasets"]) == {source_inventory.WIX, source_inventory.TECH}
    assert "synthetic source" not in json.dumps(result)
    assert "private text" not in json.dumps(result)
    train.write_bytes(blob + b" ")
    with pytest.raises(ValueError, match="integrity"):
        source_inventory.inventory(tree, train)


def test_official_wix_queue_preserves_provenance_and_withholds_source_bodies(tmp_path, monkeypatch):
    clean = (
        "Review the DNS record type and wait for the resolver to use the updated configuration. "
        * 3
    )
    article = {
        "id": "public-document-1",
        "url": "https://support.wix.com/en/article/verify-dns-settings",
        "contents": clean,
        "article_type": "article",
    }
    rows = [
        article,
        {
            **article,
            "id": "public-document-2",
            "url": "https://support.wix.com/en/article/check-dns-settings",
        },
        {
            **article,
            "id": "public-document-3",
            "url": "https://support.wix.com/en/article/backup-dns-settings",
            "contents": clean + "Patient identifier: ZZ-119084",
        },
    ]
    snapshot = ("\n".join(json.dumps(row) for row in rows) + "\n").encode()
    fixture = tmp_path / "wix.jsonl"
    fixture.write_bytes(snapshot)
    monkeypatch.setattr(source_inventory, "WIX_UPSTREAM_BYTES", len(snapshot))
    monkeypatch.setattr(
        source_inventory, "WIX_UPSTREAM_SHA256", hashlib.sha256(snapshot).hexdigest()
    )
    mirror = [
        {
            "source_id": "verify-dns-settings.md",
            "snapshot_hashes": [source_inventory.object_sha("blob", clean.encode())],
        }
    ]
    selected, excluded = source_inventory.official_wix_candidates(fixture, mirror)
    assert excluded == {"duplicate": 1, "length_or_screen": 1}
    assert len(selected) == 1 and selected[0]["mirror_body_match"]
    assert selected[0]["upstream_id"] == "public-document-1"
    assert clean not in json.dumps(selected)
    fixture.write_bytes(snapshot.replace(b"configuration", b"documentation"))
    with pytest.raises(ValueError, match="integrity"):
        source_inventory.official_wix_candidates(fixture, mirror)


def test_expanded_release_answers_engineering_cases_and_keeps_open_liberty_local(tmp_path):
    data = Path("data/portfolio-scale/expanded")
    built = tmp_path / "release"
    build_release(data / "review.json", data, built)
    catalog = ScaleRelease(built)
    assert len(catalog.records) == 374 and len(catalog.inputs) == 794
    assert all(
        row["provider_review"] is None
        for row in catalog.records
        if row["dataset"] == source_inventory.LIBERTY
    )
    with pytest.raises(ValueError, match="wholly approved"):
        LiveCatalog(built)
    assert (built / "data-notices.txt").read_bytes() == (data / "data-notices.txt").read_bytes()
    questions = Path("evaluation/portfolio-scale/expanded-questions.json")
    report = evaluate(catalog, load_cases(questions, catalog))
    assert report["matched_answers"] == len(report["cases"]) == 16
    assert portfolio_scale.STRATEGY == "sparse"


def test_prepared_hosted_packet_has_separate_licensed_mq_support(tmp_path):
    catalog = prepare_hosted_release(tmp_path / "hosted")
    assert len(catalog.records) == 260
    assert len(catalog.inputs) == len(catalog.outbound_inputs) == 475
    assert {row["dataset"] for row in catalog.records} == {
        source_inventory.WIX,
        source_inventory.TECH,
        source_inventory.MQ,
    }
    assert (
        catalog.packet_sha256 == "b7b4dca9ba6a07eda131e61de39bafa904c97ca3b2ee38cbcfd99b7a5c51b5c2"
    )
    assert all(
        catalog.outbound_scope.in_scope(item["question"])
        for scenario in catalog.scenarios
        for item in scenario["questions"]
    )
    assert source_inventory.MQ in catalog.source_notices()
    questions = Path("evaluation/portfolio-scale/hosted-local-questions.json")
    result = evaluate(catalog, load_cases(questions, catalog))
    assert result["matched_answers"] == len(result["cases"]) == 8
    comparison = "Who manages my DNS if I use Wix name servers instead of pointing?"
    with VectorStore(catalog.root / "index.db", read_only=True) as store:
        retrieved = store.search(ROLE, comparison, OfflineEmbedding(), strategy="sparse", top_k=20)
    assert len(retrieved) > 2
    pair = catalog.order_context(comparison, retrieved)
    assert {row["document_id"] for row in pair} == {
        "wix-nameservers",
        "wix-pointing",
    }
    draft = {
        "claims": [{"text": pair[0]["excerpt"], "evidence_ids": [pair[0]["evidence_id"]]}],
        "abstention_reason": None,
        "finish_reason": "stop",
        "output_tokens": None,
    }
    request = GenerationInput(comparison, None, ())
    options = {
        "exact_identifiers": True,
        "allow_comparison_completion": True,
        "products": catalog.products,
    }
    verified = verify_selected_passages(request, pair, draft, **options)
    assert {claim["text"] for claim in verified["claims"]} == {row["excerpt"] for row in pair}
    assert verify_selected_passages(request, pair[:1], draft, **options)["claims"] == []
    denied = {**draft, "claims": [], "abstention_reason": "insufficient_evidence"}
    assert verify_selected_passages(request, pair, denied, **options) == denied


def test_live_postselection_requires_timing_and_retains_only_supported_citations():
    primary, redundant = "a" * 64, "b" * 64
    propagation = "Wix issues the certificate after DNS propagation, which can take 48 hours."
    related = "Wix DNS records can show different results across several resolvers."
    rows = [
        {
            "evidence_id": primary,
            "document_id": "propagation",
            "title": "Wix certificate timing",
            "section": (),
            "excerpt": propagation,
        },
        {
            "evidence_id": redundant,
            "document_id": "dns-check",
            "title": "Wix DNS records",
            "section": (),
            "excerpt": related,
        },
    ]
    draft = {
        "claims": [
            {"text": propagation, "evidence_ids": [primary]},
            {"text": related, "evidence_ids": [redundant]},
        ],
        "abstention_reason": None,
        "finish_reason": "stop",
        "output_tokens": None,
    }
    options = {"exact_identifiers": True, "allow_supported_subset": True}
    ordinary = GenerationInput(
        "When does Wix issue the certificate after DNS propagation?", None, ()
    )
    assert (
        verify_selected_passages(ordinary, rows, draft, **options)["claims"] == draft["claims"][:1]
    )
    assert verify_selected_passages(ordinary, rows, draft, exact_identifiers=True)["claims"] == []

    short = GenerationInput(
        "Will Wix issue an HTTPS certificate within three minutes of a DNS change?", None, ()
    )
    refused = verify_selected_passages(short, rows, draft, **options)
    assert refused["claims"] == [] and refused["abstention_reason"] == "unverified_grounding"
    excerpt = "Wix issues the certificate within 3 minutes of the DNS change."
    matching = {**rows[0], "excerpt": excerpt}
    claim = {"text": excerpt, "evidence_ids": [primary]}
    assert verify_selected_passages(short, [matching], {**draft, "claims": [claim]}, **options)[
        "claims"
    ] == [claim]
