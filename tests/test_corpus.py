import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from eka import corpus
from eka.corpus import CorpusStore, PublicationConflict, TombstonedDocument
from eka.ingest import IngestionError, ingest

FIXTURES = Path(__file__).resolve().parents[1] / "data/synthetic/ag-100"
OPERATOR = "aster-operator"
ONCALL = "aster-escalation"
PARTNER = "partner-operator"
TENANT = "harbor-lab"
DOC = "operator-overview"
GROUP = {"scope": "groups", "groups": ["network-oncall"]}


@pytest.fixture
def corpus_root(tmp_path):
    return shutil.copytree(FIXTURES, tmp_path / "corpus")


def edit(root, doc_id, **fields):
    path = root / "manifest.json"
    manifest = json.loads(path.read_text())
    document = next(doc for doc in manifest["documents"] if doc["document_id"] == doc_id)
    document.update(fields)
    path.write_text(json.dumps(manifest))


def evidence_for(store, principal=OPERATOR, doc_id=DOC):
    return next(item for item in store.candidates(principal) if item["document_id"] == doc_id)


def test_publish_reopen_update_delete_and_deny(tmp_path, corpus_root):
    path = tmp_path / "store.db"
    with CorpusStore(path) as store:
        assert store.generation == 0
        assert store.candidates(OPERATOR) == []
        gen = store.publish(corpus_root, expected_generation=0)
        first = evidence_for(store)
        assert store.publish(corpus_root, expected_generation=gen) == gen
        assert evidence_for(store) == first
        assert store.evidence(OPERATOR, first["evidence_id"]) == first
        assert store.evidence(PARTNER, first["evidence_id"]) is None
        restricted = evidence_for(store, ONCALL, "escalation")
        assert store.evidence(OPERATOR, restricted["evidence_id"]) is None
        assert store.evidence(PARTNER, restricted["evidence_id"]) is None
        partner_item = evidence_for(store, PARTNER, "other-tenant")
        assert store.evidence(ONCALL, partner_item["evidence_id"]) is None
        assert {item["document_id"] for item in store.candidates(PARTNER)} == {"other-tenant"}
        assert "e42-legacy" not in {item["document_id"] for item in store.candidates(ONCALL)}
        assert store.candidates({"tenant": TENANT, "groups": ["network-oncall"]}) == []
        assert store.evidence("unknown", first["evidence_id"]) is None
        assert store.evidence(OPERATOR, "0" * 64) is None

    with CorpusStore(path) as store:
        assert store.generation == gen
        assert store.evidence(OPERATOR, first["evidence_id"]) == first
        (corpus_root / f"{DOC}.md").write_text("# Changed\n\nNew source text.\n")
        with pytest.raises(PublicationConflict):
            store.publish(corpus_root, expected_generation=0)
        assert store.publish(corpus_root, expected_generation=gen) == gen + 1
        second = evidence_for(store)
        assert second["version_id"] != first["version_id"]
        assert second["excerpt"] == "New source text."
        assert store.evidence(OPERATOR, first["evidence_id"]) is None
        with pytest.raises(PublicationConflict):
            store.delete(TENANT, DOC, expected_generation=gen)
        assert store.delete(TENANT, DOC, expected_generation=gen + 1) == gen + 2
        assert store.evidence(OPERATOR, second["evidence_id"]) is None
        assert store.delete(TENANT, DOC, expected_generation=gen + 2) == gen + 2

    with CorpusStore(path) as store:
        with pytest.raises(TombstonedDocument):
            store.publish(corpus_root, expected_generation=gen + 2)
        assert store.generation == gen + 2
        assert DOC not in {item["document_id"] for item in store.candidates(ONCALL)}
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT count(*) FROM versions WHERE document_id = ?", (DOC,)
        ).fetchone() == (0,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_policy_only_publication_preserves_content_version(tmp_path, corpus_root):
    legacy_before = ingest(corpus_root)
    with CorpusStore(tmp_path / "store.db") as store:
        gen = store.publish(corpus_root, expected_generation=0)
        old = evidence_for(store, ONCALL)
        edit(corpus_root, DOC, visibility=GROUP)
        assert ingest(corpus_root) != legacy_before
        assert store.publish(corpus_root, expected_generation=gen) == gen + 1
        new = evidence_for(store, ONCALL)
        assert new["version_id"] == old["version_id"]
        assert new["evidence_id"] != old["evidence_id"]
        assert store.evidence(ONCALL, old["evidence_id"]) is None
        assert store.evidence(OPERATOR, new["evidence_id"]) is None
        edit(corpus_root, DOC, visibility={"scope": "tenant"})
        assert store.publish(corpus_root, expected_generation=gen + 1) == gen + 2
        assert evidence_for(store)["version_id"] == old["version_id"]


@pytest.mark.parametrize("restrict", [{"visibility": GROUP}, {"state": "superseded"}])
def test_revocation_precedes_body_preparation_and_survives_failure(
    tmp_path, corpus_root, monkeypatch, restrict
):
    path = tmp_path / "store.db"
    with CorpusStore(path) as store, CorpusStore(path) as reader:
        gen = store.publish(corpus_root, expected_generation=0)
        old = evidence_for(store)
        edit(corpus_root, DOC, **restrict)
        (corpus_root / f"{DOC}.md").unlink()
        prepare = corpus._prepare

        def observe(root_fd, entry):
            assert reader.generation == gen + 1
            assert reader.evidence(OPERATOR, old["evidence_id"]) is None
            assert DOC not in {item["document_id"] for item in reader.candidates(OPERATOR)}
            return prepare(root_fd, entry)

        monkeypatch.setattr(corpus, "_prepare", observe)
        with pytest.raises(IngestionError):
            store.publish(corpus_root, expected_generation=gen)
    with CorpusStore(path) as reopened:
        assert reopened.generation == gen + 1
        assert DOC not in {item["document_id"] for item in reopened.candidates(OPERATOR)}


def test_competing_publication_fences_prepared_grant_even_when_restriction_is_unchanged(
    tmp_path, corpus_root, monkeypatch
):
    path = tmp_path / "store.db"
    restrictive = tmp_path / "restrictive"
    shutil.copytree(corpus_root, restrictive)
    edit(restrictive, DOC, visibility=GROUP)
    with CorpusStore(path) as first, CorpusStore(path) as second:
        gen = first.publish(restrictive, expected_generation=0)
        (restrictive / f"{DOC}.md").unlink()
        prepare = corpus._prepare

        def interleave(root_fd, entry):
            monkeypatch.setattr(corpus, "_prepare", prepare)
            with pytest.raises(IngestionError):
                second.publish(restrictive, expected_generation=gen)
            assert second.generation == gen
            return prepare(root_fd, entry)

        monkeypatch.setattr(corpus, "_prepare", interleave)
        with pytest.raises(PublicationConflict):
            first.publish(corpus_root, expected_generation=gen)
        assert DOC not in {item["document_id"] for item in second.candidates(OPERATOR)}


def test_second_transaction_rolls_back_content_and_grants_but_keeps_revocation(
    tmp_path, corpus_root
):
    path = tmp_path / "store.db"
    with CorpusStore(path) as store:
        gen = store.publish(corpus_root, expected_generation=0)
        old = evidence_for(store, ONCALL, "diagnostics")
        edit(corpus_root, DOC, visibility=GROUP)
        edit(corpus_root, "escalation", visibility={"scope": "tenant"})
        (corpus_root / "diagnostics.md").write_text("Uncommitted replacement text.\n")
        (corpus_root / "other-tenant.md").write_text("Rejected replacement text.\n")
        with sqlite3.connect(path) as db:
            db.execute("""
                CREATE TRIGGER reject_final_version BEFORE INSERT ON versions
                WHEN NEW.document_id = 'other-tenant'
                BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END;
            """)
        with pytest.raises(sqlite3.IntegrityError, match="synthetic write failure"):
            store.publish(corpus_root, expected_generation=gen)
        assert store.generation == gen + 1
        assert evidence_for(store, ONCALL, "diagnostics")["version_id"] == old["version_id"]
        assert {DOC, "escalation"}.isdisjoint(
            item["document_id"] for item in store.candidates(OPERATOR)
        )


def test_supersede_and_reactivate_never_resurrects_old_evidence(tmp_path, corpus_root):
    with CorpusStore(tmp_path / "store.db") as store:
        gen = store.publish(corpus_root, expected_generation=0)
        old = evidence_for(store)
        edit(corpus_root, DOC, state="superseded")
        gen = store.publish(corpus_root, expected_generation=gen)
        assert DOC not in {item["document_id"] for item in store.candidates(ONCALL)}
        edit(corpus_root, DOC, state="active")
        store.publish(corpus_root, expected_generation=gen)
        assert evidence_for(store)["version_id"] == old["version_id"]
        assert store.evidence(OPERATOR, old["evidence_id"]) is None


def test_concurrent_delete_stops_prepared_publication(tmp_path, corpus_root, monkeypatch):
    path = tmp_path / "store.db"
    with CorpusStore(path) as writer, CorpusStore(path) as deleter:
        gen = writer.publish(corpus_root, expected_generation=0)
        old = evidence_for(writer)
        prepare = corpus._prepare

        def interleave(root_fd, entry):
            monkeypatch.setattr(corpus, "_prepare", prepare)
            assert deleter.delete(TENANT, DOC, expected_generation=gen) == gen + 1
            return prepare(root_fd, entry)

        (corpus_root / f"{DOC}.md").write_text("Prepared before deletion.\n")
        monkeypatch.setattr(corpus, "_prepare", interleave)
        with pytest.raises(PublicationConflict):
            writer.publish(corpus_root, expected_generation=gen)
        assert writer.evidence(OPERATOR, old["evidence_id"]) is None
        with pytest.raises(TombstonedDocument):
            writer.publish(corpus_root, expected_generation=gen + 1)


def test_mixed_policy_change_does_not_grant_new_groups_on_failure(tmp_path, corpus_root):
    path = tmp_path / "store.db"
    edit(corpus_root, DOC, visibility=GROUP)
    with CorpusStore(path) as store:
        gen = store.publish(corpus_root, expected_generation=0)
        old = evidence_for(store, ONCALL)
        edit(corpus_root, DOC, visibility={"scope": "groups", "groups": ["different-team"]})
        (corpus_root / f"{DOC}.md").unlink()
        with pytest.raises(IngestionError):
            store.publish(corpus_root, expected_generation=gen)
        assert store.generation == gen + 1
        assert store.evidence(ONCALL, old["evidence_id"]) is None
    with sqlite3.connect(path) as db:
        assert [
            json.loads(row[0])
            for row in db.execute(
                "SELECT visibility FROM policies WHERE document_id = ? ORDER BY revision", (DOC,)
            )
        ] == [GROUP, {"scope": "deny"}]
