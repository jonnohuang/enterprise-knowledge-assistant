import json
import shutil
from contextlib import closing
from datetime import datetime
from unittest.mock import patch

import pytest
from test_corpus import GROUP, OPERATOR, edit
from test_retrieval_experiment import FIXTURES, build_index

from eka import retrieval, semantic_hosted
from eka.development import PACIFIC, DevelopmentTransport, DevelopmentUsage
from eka.development_quota import ProjectQuotas
from eka.egress import CampaignFailure
from eka.embeddings import OfflineEmbedding
from eka.evaluate_hosted import mock_wire
from eka.evaluate_retrieval import load_fixtures
from eka.hosted import EmbeddingRequest
from eka.reranking import device_rank
from eka.retrieval import IndexUnavailable, VectorStore


def test_shared_ranking_preserves_comparators_and_reuses_embedding(tmp_path):
    embedding = OfflineEmbedding()
    database = tmp_path / "index.db"
    build_index(database, FIXTURES / "corpus", embedding)
    with VectorStore(database, read_only=True) as store:
        question = "Where does an Oriole cassette go and which ticket does it need?"
        with patch.object(embedding, "embed", wraps=embedding.embed) as embed:
            build, rankings, _ = store.comparison_snapshot(OPERATOR, question, embedding)
            embed.assert_called_once_with((question,))
        for strategy in ("dense", "sparse", "rrf"):
            expected_build, expected = store.search_snapshot(
                OPERATOR, question, embedding, strategy=strategy
            )
            assert build == expected_build
            assert rankings[strategy][:5] == expected
        assert len(rankings["rrf_shallow"]) == 8 < len(rankings["rrf"])
        assert store.comparison_snapshot({"tenant": "harbor-lab"}, question, embedding) == (
            None,
            {},
            {},
        )


def test_comparison_fails_closed_during_ranking(tmp_path, monkeypatch):
    embedding = OfflineEmbedding()
    corpus = shutil.copytree(FIXTURES / "corpus", tmp_path / "corpus")
    database = tmp_path / "index.db"
    build_index(database, corpus, embedding)
    sparse = retrieval._sparse_rank
    with VectorStore(database, read_only=True) as reader, VectorStore(database) as writer:

        def revoke(*args):
            ranked = sparse(*args)
            edit(corpus, "oriole-code", visibility=GROUP)
            writer.publish(corpus, expected_generation=writer.generation)
            return ranked

        monkeypatch.setattr(retrieval, "_sparse_rank", revoke)
        with pytest.raises(IndexUnavailable, match="current index|ranking"):
            reader.comparison_snapshot(OPERATOR, "CX-18.4", embedding)


def test_device_ranking_requires_an_unambiguous_repeated_title_prefix():
    pool = [
        {"document_id": "a1", "title": "Fiction-A routing"},
        {"document_id": "b1", "title": "Fiction-B labeling"},
        {"document_id": "b2", "title": "Fiction-B guides"},
        {"document_id": "a2", "title": "Fiction-A procedures"},
    ]
    ranked, _ = device_rank("Do Fiction-A and Fiction-B share settings?", pool)
    assert ranked == pool
    ranked, _ = device_rank("Where is the Fiction-B guide?", pool)
    assert [row["document_id"] for row in ranked] == ["b1", "b2", "a1", "a2"]


@pytest.fixture
def standing(tmp_path, monkeypatch):
    monkeypatch.setattr(semantic_hosted.Path, "home", lambda: tmp_path)
    shared = tmp_path / ".local/share/eka/eka23-development"
    return shared, DevelopmentUsage(shared)


def test_hosted_budget_stop_does_not_dispatch_or_make_an_index(standing):
    shared, usage = standing
    with closing(usage.connect()) as db, db:
        status = ProjectQuotas().daily_snapshot(
            db, "gemini-embedding-001", datetime.now(PACIFIC).timestamp()
        )
        db.executemany(
            """INSERT INTO development_attempt(day, started, model, method)
               VALUES (?, 0, 'gemini-embedding-001', 'embedContent')""",
            [(status["day_pacific"],)] * (status["remaining"] - 7),
        )
    before = usage.path.read_bytes()
    with patch.object(DevelopmentTransport, "from_env") as setup:
        report = semantic_hosted.hosted("pilot")
        setup.assert_not_called()
    assert report["minimum_attempts"] == 29
    assert report["attempts_with_retry_headroom"] == 87
    assert report["quota_before"]["remaining"] == 7
    assert report["stop_reason"] == "insufficient_daily_allowance"
    assert report["execution"]["stop"]["category"] == "operational"
    assert report["execution"]["security_stops"] == 0
    assert report["execution"]["completed_cases"] == 0
    assert report["provider_attempts"] == 0
    assert usage.path.read_bytes() == before
    assert not (shared / "retrieval-r1-semantic").exists()


def test_hosted_modified_fixture_is_explicit_setup_security_stop(standing, tmp_path, monkeypatch):
    _, usage = standing
    modified = shutil.copytree(FIXTURES, tmp_path / "modified")
    (modified / "development.jsonl").write_text("tampered input\n")
    monkeypatch.setattr(semantic_hosted, "FIXTURES", modified)
    before = usage.path.read_bytes()
    with patch.object(DevelopmentTransport, "from_env") as setup:
        report = semantic_hosted.hosted("pilot")
        setup.assert_not_called()
    assert report["execution"]["stop"]["category"] == "security"
    assert report["execution"]["stop"]["stage"] == "setup"
    assert report["execution"]["security_stops"] == 1
    assert report["execution"]["unattempted_cases"] == 6
    assert report["provider_attempts"] == 0
    assert usage.path.read_bytes() == before


def test_hosted_unsafe_ledger_permissions_report_setup_denial(standing):
    _, usage = standing
    usage.path.chmod(0o644)
    with patch.object(DevelopmentTransport, "from_env") as setup:
        report = semantic_hosted.hosted("pilot")
        setup.assert_not_called()
    assert report["execution"]["stop"]["category"] == "security"
    assert report["execution"]["stop"]["stage"] == "setup"
    assert report["execution"]["security_stops"] == 1
    assert report["execution"]["attempted_cases"] == 0
    assert report["provider_attempts"] == 0


def test_hosted_pilot_reuses_index_and_query_across_strategies(standing, monkeypatch):
    shared, usage = standing
    sent = []

    def wire(url, encoded, deadline):
        payload = json.loads(encoded)
        sent.append((url, payload))
        assert deadline > 0
        return mock_wire(url, encoded, deadline)

    def transport(cls, *, existing_state, **options):
        assert existing_state == shared
        assert options["allow_document_embeddings"]
        return cls(usage, wire, "gemini-3.1-flash-lite", **options)

    monkeypatch.setattr(DevelopmentTransport, "from_env", classmethod(transport))
    pilot = semantic_hosted.hosted("pilot")
    assert pilot["provider_attempts"] == 29
    assert pilot["attempt_outcomes"] == {"ok": 29}
    assert len(pilot["cases"]) == 6
    assert all(len(case) == 7 for case in pilot["cases"].values())
    assert all("CANARY-808.A" not in json.dumps(packet) for _, packet in sent)
    assert all("LEGACY-662" not in json.dumps(packet) for _, packet in sent)
    assert all(url.endswith(":embedContent") for url, _ in sent)
    assert [p["taskType"] for _, p in sent] == ["RETRIEVAL_DOCUMENT"] * 23 + ["RETRIEVAL_QUERY"] * 6
    database = shared / "retrieval-r1-semantic/index.db"
    before = database.read_bytes()
    remaining = semantic_hosted.hosted("remaining")
    assert remaining["provider_attempts"] == 12
    assert len(remaining["cases"]) == 12
    assert all(p["taskType"] == "RETRIEVAL_QUERY" for _, p in sent[29:])
    assert database.read_bytes() == before


def test_egress_approval_denies_modified_question_and_unscoped_transport(tmp_path):
    corpus = shutil.copytree(FIXTURES / "corpus", tmp_path / "corpus")
    _, cases = load_fixtures(FIXTURES)
    approvals = semantic_hosted.FixtureApprovals(corpus, cases)
    embedding = OfflineEmbedding()
    database = tmp_path / "index.db"
    build_index(database, corpus, embedding)
    with VectorStore(database, read_only=True) as store:
        modified = dict(cases[0], question="Unapproved request body")
        with pytest.raises(CampaignFailure) as failure, approvals.scope(store, modified, embedding):
            pytest.fail("A modified query gained a dispatch scope")
        assert failure.value.reason == "forbidden"

    with pytest.raises(CampaignFailure) as failure:
        approvals.check_question((cases[0]["question"],))
    assert failure.value.reason == "forbidden"
    usage = DevelopmentUsage(tmp_path)
    with patch("eka.development._request") as wire:
        request = EmbeddingRequest("gemini-embedding-001", "RETRIEVAL_QUERY", 768, ("Synthetic",))
        transport = DevelopmentTransport(usage, wire, "gemini-3.1-flash-lite")
        with pytest.raises(CampaignFailure) as failure:
            transport(request, timeout_seconds=2)
        assert failure.value.reason == "forbidden"
        wire.assert_not_called()
