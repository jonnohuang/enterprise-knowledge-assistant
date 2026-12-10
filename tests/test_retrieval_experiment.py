import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from test_corpus import GROUP, ONCALL, OPERATOR, PARTNER, TENANT, edit

from eka import retrieval
from eka.embeddings import OfflineEmbedding
from eka.evaluate_retrieval import evaluate
from eka.retrieval import IndexUnavailable, RetrievalStrategy, VectorStore

FIXTURES = Path(__file__).resolve().parents[1] / "evaluation/retrieval-r1"
EXPERIMENTAL = (RetrievalStrategy.SPARSE, RetrievalStrategy.RRF)


@pytest.fixture
def corpus(tmp_path):
    root = shutil.copytree(FIXTURES / "corpus", tmp_path / "corpus")
    return tmp_path / "index.db", root


def build_index(database, root, embedding):
    with VectorStore(database) as store:
        generation = store.publish(root, expected_generation=0)
        store.build_index(embedding, expected_generation=generation)


def test_sparse_technical_identifiers_and_shared_evidence(corpus):
    database, root = corpus
    embedding = OfflineEmbedding()
    build_index(database, root, embedding)
    with VectorStore(database, read_only=True) as store:
        assert store.search(OPERATOR, "CX-18.4", embedding) == store.search(
            OPERATOR, "CX-18.4", embedding, strategy="dense"
        )
        dense = store.search(OPERATOR, "CX-18.4", embedding, top_k=50)
        rrf = store.search(OPERATOR, "CX-18.4", embedding, strategy="rrf", top_k=50)
        with patch.object(
            embedding, "embed", side_effect=AssertionError("sparse embedded a query")
        ):
            build, sparse = store.search_snapshot(
                OPERATOR, "ＣＸ-18.4", embedding, strategy="sparse"
            )
            assert [hit["document_id"] for hit in sparse] == ["oriole-code"]
            hit = sparse[0]
            assert hit["evidence_id"] == rrf[0]["evidence_id"]
            assert hit["evidence_id"] in {item["evidence_id"] for item in dense}
            assert hit["excerpt"].endswith("with the carriage parked.")
            assert (
                store.revalidate(OPERATOR, build, (hit["evidence_id"],))[0]["excerpt"]
                == hit["excerpt"]
            )
            assert store.indexed_evidence(PARTNER, hit["evidence_id"]) is None
            assert store.search(OPERATOR, '"***()', embedding, strategy="sparse") == []
            with pytest.raises(ValueError):
                store.search(OPERATOR, "CX-18.4", embedding, strategy="bad")
            with pytest.raises(ValueError, match="top_k"):
                store.search(OPERATOR, "CX-18.4", embedding, strategy="rrf", top_k=51)


@pytest.mark.parametrize("strategy", EXPERIMENTAL)
def test_ineligible_chunks_do_not_influence_ranking(corpus, tmp_path, strategy):
    mixed, root = corpus
    clean = tmp_path / "clean.db"
    embedding = OfflineEmbedding()
    build_index(mixed, root, embedding)
    manifest = root / "manifest.json"
    data = json.loads(manifest.read_text())
    data["documents"] = [
        row
        for row in data["documents"]
        if row["tenant_id"] == TENANT
        and row["state"] == "active"
        and row["visibility"]["scope"] == "tenant"
        and row["firmware"] != ["4.7"]
    ]
    manifest.write_text(json.dumps(data))
    build_index(clean, root, embedding)
    question = '"CX-18.4" OR body:* NEAR(PARTNER-501, CANARY-642.A) GATE_22-X LEGACY-662'
    with VectorStore(mixed, read_only=True) as store, VectorStore(clean, read_only=True) as pruned:
        kwargs = {"strategy": strategy, "firmware": "4.2", "top_k": 50}
        build, actual = store.search_snapshot(OPERATOR, question, embedding, **kwargs)
        expected = pruned.search(OPERATOR, question, embedding, **kwargs)
        assert actual
        assert [{k: v for k, v in row.items() if k != "evidence_id"} for row in actual] == [
            {k: v for k, v in row.items() if k != "evidence_id"} for row in expected
        ]
        code = next(hit for hit in actual if hit["document_id"] == "oriole-code")
        assert "feed collar" in code["excerpt"]
        partner = store.search(PARTNER, question, embedding, **kwargs)
        assert partner[0]["document_id"] == code["document_id"]
        assert "orange cradle" in partner[0]["excerpt"]
        assert store.indexed_evidence(OPERATOR, partner[0]["evidence_id"]) is None
        oncall = store.search(ONCALL, "CANARY-642.A", embedding, **kwargs)
        assert oncall[0]["document_id"] == "oriole-oncall"
        assert store.indexed_evidence(OPERATOR, oncall[0]["evidence_id"]) is None
        assert store.search({"tenant": TENANT}, question, embedding, **kwargs) == []
        firmware = next(row for row in actual if row["document_id"] == "oriole-reset-42")
        with pytest.raises(IndexUnavailable, match="evidence"):
            store.revalidate(OPERATOR, build, (firmware["evidence_id"],), firmware="4.7")


@pytest.mark.parametrize("strategy", EXPERIMENTAL)
def test_ranking_fails_closed_on_restriction_and_version_changes(corpus, monkeypatch, strategy):
    path, root = corpus
    embedding = OfflineEmbedding()
    build_index(path, root, embedding)
    rank = retrieval._sparse_rank
    with VectorStore(path, read_only=True) as reader, VectorStore(path) as writer:
        question = "CX-18.4"
        build, hits = reader.search_snapshot(OPERATOR, question, embedding, strategy=strategy)
        old_id = hits[0]["evidence_id"]
        assert hits[0]["document_id"] == "oriole-code"

        def rank_during_revocation(*args):
            results = rank(*args)
            edit(root, "oriole-code", visibility=GROUP)
            writer.publish(root, expected_generation=writer.generation)
            return results

        with monkeypatch.context() as patcher:
            patcher.setattr(retrieval, "_sparse_rank", rank_during_revocation)
            with pytest.raises(IndexUnavailable, match="index|ranking"):
                reader.search(OPERATOR, question, embedding, strategy=strategy)
        assert reader.indexed_evidence(OPERATOR, old_id) is None
        with pytest.raises(IndexUnavailable):
            reader.revalidate(OPERATOR, build, (old_id,))
        with pytest.raises(IndexUnavailable):
            reader.search(ONCALL, question, embedding, strategy=strategy)
        writer.build_index(embedding, expected_generation=writer.generation)
        private = reader.search(ONCALL, question, embedding, strategy=strategy)[0]
        assert private["document_id"] == "oriole-code"
        assert private["evidence_id"] != old_id
        assert all(
            row["document_id"] != "oriole-code"
            for row in reader.search(OPERATOR, question, embedding, strategy=strategy)
        )

        (root / "oriole-code.md").write_text("# Replacement\n\nCX-18.4 uses a new violet collar.\n")
        writer.publish(root, expected_generation=writer.generation)
        writer.build_index(embedding, expected_generation=writer.generation)
        assert reader.indexed_evidence(ONCALL, private["evidence_id"]) is None
        current = reader.search(ONCALL, question, embedding, strategy=strategy)[0]
        assert current["excerpt"] == "CX-18.4 uses a new violet collar."
        writer.delete(TENANT, "oriole-code", expected_generation=writer.generation)
        assert reader.indexed_evidence(ONCALL, current["evidence_id"]) is None
        with pytest.raises(IndexUnavailable):
            reader.search(ONCALL, question, embedding, strategy=strategy)


def test_experiment_reproduces_ranks_on_fresh_builds():
    first = evaluate(root=FIXTURES, pilot=True, repeats=1)
    second = evaluate(root=FIXTURES, pilot=True, repeats=1)
    assert first["fixture_sha256"] == second["fixture_sha256"]
    assert first["cases"] == second["cases"]
    assert all(
        row["authorization_violation_cases"] == [0, 6] for row in first["comparison"].values()
    )
    assert first["cases"]["oriole-handoff"]["changed_ranks"]["rrf"]
