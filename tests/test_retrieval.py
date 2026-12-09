import math
import shutil
import sqlite3
from pathlib import Path

import pytest
from test_corpus import DOC, GROUP, ONCALL, OPERATOR, PARTNER, TENANT, edit

from eka.corpus import CorpusStore, PublicationConflict
from eka.embeddings import (
    MAX_BATCH,
    EmbeddingError,
    EmbeddingProfile,
    OfflineEmbedding,
    embed_normalized,
)
from eka.ingest import IngestionError
from eka.retrieval import IndexUnavailable, VectorStore


class Provider:
    profile = EmbeddingProfile("known", 2, "1")

    def __init__(self, response=None):
        self.calls = []
        self.response = response if response is not None else lambda texts: [(3, 0)] * len(texts)

    def embed(self, texts):
        self.calls.append(texts)
        return self.response(texts)


@pytest.fixture
def local(tmp_path):
    root = shutil.copytree(
        Path(__file__).resolve().parents[1] / "data/synthetic/ag-100", tmp_path / "corpus"
    )
    path = tmp_path / "corpus.db"
    with CorpusStore(path) as store:
        assert store.publish(root, expected_generation=0) == 1
    return path, root


def test_offline_adapter_is_deterministic_and_normalized():
    provider = OfflineEmbedding()
    first = embed_normalized(provider, provider.profile, ("E42 RESET", "!!!"))
    assert first == embed_normalized(provider, provider.profile, ("e42 reset", "???"))
    assert all(math.hypot(*vector) == pytest.approx(1) for vector in first)
    assert first[0] != first[1]
    with pytest.raises(ValueError, match="batch size"):
        embed_normalized(provider, provider.profile, ("text",) * (MAX_BATCH + 1))


@pytest.mark.parametrize(
    "response",
    [[], [[1]], [[1, 2, 3]], [[0, 0]], [[math.nan, 1]], [[1, math.inf]], [[True, 0]], [["1", 0]]],
)
def test_invalid_vectors(response):
    provider = Provider(lambda _: response)
    with pytest.raises(EmbeddingError):
        embed_normalized(provider, provider.profile, ("synthetic",))


def test_cosine_normalization_handles_extreme_finite_values():
    provider = Provider(lambda _: [(1.7e308, 1.7e308), (5e-324, 5e-324)])
    vectors = embed_normalized(provider, provider.profile, ("a", "b"))
    assert vectors[0] == vectors[1] == pytest.approx([2**-0.5] * 2)


def test_ranking_ties_firmware_authorization_and_reopen(local):
    path, _ = local
    provider = Provider()
    with VectorStore(path) as store:
        chunks = store.candidates(ONCALL)
        best = next(item["excerpt"] for item in chunks if item["document_id"] == DOC)
        restricted = {item["excerpt"] for item in chunks if item["document_id"] == "escalation"}
        provider.response = lambda texts: [
            (100, 0) if value in {best, "question"} else (2, 0) if value in restricted else (0, 1)
            for value in texts
        ]
        assert store.build_index(provider, expected_generation=1) == 1

    with VectorStore(path) as store, sqlite3.connect(path) as db:
        provider.calls.clear()
        hits = store.search(OPERATOR, " question ", provider, firmware="2.3", top_k=50)
        assert provider.calls == [("question",)]
        assert hits[0]["excerpt"] == best
        assert hits[0]["score"] == pytest.approx(1)
        assert all(row["score"] == 0 for row in hits[1:])
        chunks = db.execute(
            "SELECT chunk_id, json_extract(payload, '$.text') FROM chunks ORDER BY chunk_id"
        ).fetchall()
        tied = {row["excerpt"] for row in hits[1:]}
        assert [row["excerpt"] for row in hits[1:]] == [body for _, body in chunks if body in tied]
        assert {row["document_id"] for row in hits}.isdisjoint(
            {"e42-legacy", "e42-firmware-21", "escalation", "other-tenant"}
        )
        assert "e42-firmware-23" in {row["document_id"] for row in hits}
        assert store.search(OPERATOR, "question", provider, firmware="2.3", top_k=1) == hits[:1]
        assert all(not row["firmware"] for row in store.search(OPERATOR, "question", provider))
        assert {
            row["document_id"]
            for row in store.search(PARTNER, "question", provider, firmware="2.3")
        } == {"other-tenant"}
        oncall = store.search(ONCALL, "question", provider, firmware="2.3", top_k=50)
        secret = next(row for row in oncall if row["document_id"] == "escalation")
        assert secret["score"] == pytest.approx(1)
        assert store.indexed_evidence(ONCALL, secret["evidence_id"]) == {
            key: value for key, value in secret.items() if key != "score"
        }
        assert store.indexed_evidence(OPERATOR, secret["evidence_id"]) is None
        assert store.indexed_evidence(PARTNER, secret["evidence_id"]) is None
        assert store.evidence(ONCALL, secret["evidence_id"]) is None
        provider.calls.clear()
        assert store.search("unknown", "question", provider) == []
        assert store.search({"tenant": TENANT, "groups": GROUP}, "question", provider) == []
        with pytest.raises(ValueError, match="top_k"):
            store.search(OPERATOR, "question", provider, top_k=51)
        assert not provider.calls


def test_update_reuses_vectors_and_profile_change_requires_full_rebuild(local):
    path, root = local
    provider = Provider()
    with VectorStore(path) as store:
        store.build_index(provider, expected_generation=1)
        initial_count = sum(map(len, provider.calls))
        evidence = store.search(OPERATOR, "question", provider)[0]["evidence_id"]
        (root / f"{DOC}.md").write_text("# Updated\n\nReplacement.\n")
        assert store.publish(root, expected_generation=1) == 2
        with pytest.raises(IndexUnavailable):
            store.search(OPERATOR, "question", provider)
        assert store.indexed_evidence(OPERATOR, evidence) is None
        provider.calls.clear()
        assert store.build_index(provider, expected_generation=2) == 2
        assert provider.calls == [("Replacement.",)]
        evidence = store.search(OPERATOR, "question", provider)[0]["evidence_id"]
        new = Provider()
        new.profile = EmbeddingProfile("known", 3, "2")
        new.response = lambda texts: [(0, 0, 1)] * len(texts)
        with pytest.raises(IndexUnavailable):
            store.search(OPERATOR, "question", new)
        assert not new.calls
        assert store.build_index(new, expected_generation=2) == 3
        assert sum(map(len, new.calls)) > 1
        assert initial_count >= sum(map(len, new.calls))
        assert store.indexed_evidence(OPERATOR, evidence) is None
        with pytest.raises(IndexUnavailable):
            store.search(OPERATOR, "question", provider)
        assert store.search(OPERATOR, "question", new)


def test_provider_failure_preserves_published_build(local):
    path, _ = local

    def fail(_):
        raise RuntimeError("private provider diagnostic")

    provider = Provider()
    failing = Provider(fail)
    failing.profile = EmbeddingProfile("other", 2, "1")
    with VectorStore(path) as store:
        store.build_index(provider, expected_generation=1)
        before = store.search(OPERATOR, "question", provider)
        with pytest.raises(EmbeddingError, match="^Embedding provider failed$"):
            store.build_index(failing, expected_generation=1)
        assert store.search(OPERATOR, "question", provider) == before
        provider.response = fail
        with pytest.raises(EmbeddingError, match="^Embedding provider failed$"):
            store.search(OPERATOR, "question", provider)


def test_competing_index_attempt_fences_commit(local):
    path, _ = local
    with VectorStore(path) as first, VectorStore(path) as second:

        def interleave(texts):
            assert second.build_index(Provider(), expected_generation=1) == 1
            return [(0, 1)] * len(texts)

        with pytest.raises(PublicationConflict, match="overtaken"):
            first.build_index(Provider(interleave), expected_generation=1)
        assert all(row["score"] == 1 for row in first.search(OPERATOR, "q", Provider()))


def test_corpus_change_during_preparation_fences_commit(local):
    path, root = local
    with VectorStore(path) as index, CorpusStore(path) as writer:

        def interleave(texts):
            edit(root, DOC, visibility=GROUP)
            assert writer.publish(root, expected_generation=1) == 2
            return [(1, 0)] * len(texts)

        with pytest.raises(PublicationConflict, match="generation"):
            index.build_index(Provider(interleave), expected_generation=1)
        with pytest.raises(IndexUnavailable):
            index.search(ONCALL, "q", Provider())


def test_delete_during_query_removes_vectors_and_invalidates_evidence(local):
    path, _ = local
    provider = Provider()
    with VectorStore(path) as index, CorpusStore(path) as writer, sqlite3.connect(path) as db:
        index.build_index(provider, expected_generation=1)
        hit = next(
            row
            for row in index.search(OPERATOR, "q", provider, top_k=50)
            if row["document_id"] == DOC
        )
        chunk_ids = db.execute(
            "SELECT chunk_id FROM chunks WHERE version_id = ?", (hit["version_id"],)
        ).fetchall()
        assert chunk_ids

        def interleave(texts):
            assert texts == ("q",)
            assert writer.delete(TENANT, DOC, expected_generation=1) == 2
            return [(1, 0)]

        provider.response = interleave
        with pytest.raises(IndexUnavailable):
            index.search(OPERATOR, "q", provider)
        assert index.indexed_evidence(OPERATOR, hit["evidence_id"]) is None
        assert all(
            db.execute("SELECT 1 FROM vectors WHERE chunk_id = ?", row).fetchone() is None
            for row in chunk_ids
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_restrictive_corpus_update_invalidates_index_and_preserves_revocation(local):
    path, root = local
    provider = Provider()
    with VectorStore(path) as index:
        index.build_index(provider, expected_generation=1)
        evidence = next(
            row["evidence_id"]
            for row in index.search(OPERATOR, "q", provider, top_k=50)
            if row["document_id"] == DOC
        )
        edit(root, DOC, visibility=GROUP)
        (root / f"{DOC}.md").unlink()
        with pytest.raises(IngestionError):
            index.publish(root, expected_generation=1)
        assert index.indexed_evidence(OPERATOR, evidence) is None
        with pytest.raises(IndexUnavailable):
            index.search(ONCALL, "q", provider)
        provider.calls.clear()
        index.build_index(provider, expected_generation=2)
        assert provider.calls == []
        assert DOC not in {
            row["document_id"] for row in index.search(OPERATOR, "q", provider, top_k=50)
        }
        assert DOC in {row["document_id"] for row in index.search(ONCALL, "q", provider, top_k=50)}
        assert index.indexed_evidence(ONCALL, evidence) is None


def test_batches_are_bounded_and_failed_late_batch_cannot_publish(local):
    path, root = local
    (root / f"{DOC}.md").write_text(
        "\n\n".join(f"# Heading {i}\n\nSynthetic body {i}." for i in range(MAX_BATCH + 1))
    )
    with VectorStore(path) as index:
        generation = index.publish(root, expected_generation=1)

        def malformed_tail(texts):
            return [(1, 0)] * len(texts) if len(texts) == MAX_BATCH else [(0, 0)] * len(texts)

        failing = Provider(malformed_tail)
        with pytest.raises(EmbeddingError, match="zero norm"):
            index.build_index(failing, expected_generation=generation)
        assert [len(batch) for batch in failing.calls][0] == MAX_BATCH
        assert len(failing.calls) == 2
        with pytest.raises(IndexUnavailable):
            index.search(OPERATOR, "q", failing)
        provider = Provider()
        assert index.build_index(provider, expected_generation=generation) == 1
        assert [len(batch) for batch in provider.calls] == [len(batch) for batch in failing.calls]
        assert index.search(OPERATOR, "q", provider)


def test_vector_insert_failure_rolls_back_build_and_rows(local):
    path, _ = local
    provider = Provider()
    with VectorStore(path) as index, sqlite3.connect(path) as db:
        index.build_index(provider, expected_generation=1)
        before = index.search(OPERATOR, "q", provider)
        db.execute("""
            CREATE TRIGGER reject_vector BEFORE INSERT ON vectors
            BEGIN SELECT RAISE(ABORT, 'synthetic insert failure'); END;
        """)
        other = Provider(lambda texts: [(0, 1)] * len(texts))
        other.profile = EmbeddingProfile("known", 2, "2")
        with pytest.raises(sqlite3.IntegrityError, match="synthetic insert failure"):
            index.build_index(other, expected_generation=1)
        assert index.search(OPERATOR, "q", provider) == before
        with pytest.raises(IndexUnavailable):
            index.search(OPERATOR, "q", other)
        db.execute("DROP TRIGGER reject_vector")
        assert index.build_index(other, expected_generation=1) == 2
        assert index.indexed_evidence(OPERATOR, before[0]["evidence_id"]) is None
