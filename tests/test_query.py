import shutil
from dataclasses import asdict
from uuid import UUID

import pytest
from test_corpus import FIXTURES, GROUP, ONCALL, OPERATOR, PARTNER, TENANT, edit
from test_retrieval import Provider

from eka.corpus import CorpusStore
from eka.embeddings import OfflineEmbedding
from eka.generation import OfflineGeneration
from eka.query import GenerationUnavailable, InvalidGeneration, QueryService
from eka.retrieval import IndexUnavailable, VectorStore

QUESTION = "What does E42 mean?"
RUNBOOK = "e42-firmware-23"


class RecordingGenerator:
    def __init__(self, respond):
        self.calls = []
        self.respond = respond

    def generate(self, request):
        self.calls.append(request)
        return self.respond(request)


@pytest.fixture
def local(tmp_path):
    root = shutil.copytree(FIXTURES, tmp_path / "corpus")
    path = tmp_path / "corpus.db"
    with CorpusStore(path) as store:
        store.publish(root, expected_generation=0)
    return path, root


def draft(text, *ids):
    return {
        "claims": [{"text": text, "evidence_ids": list(ids)}],
        "abstention_reason": None,
        "finish_reason": "stop",
        "output_tokens": None,
    }


def assert_abstained(result, reason):
    assert result.status == "abstained"
    assert result.abstention_reason == reason
    assert result.claims == result.evidence == ()


def test_offline_answer_has_only_current_cited_evidence(local):
    path, _ = local
    embedding = OfflineEmbedding()
    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        service = QueryService(store, embedding, OfflineGeneration())
        result = service.query(OPERATOR, f" {QUESTION} ", firmware="2.3")
        assert UUID(result.request_id).version == 4
        assert result.status == "answered"
        assert result.abstention_reason is None
        (source,) = result.evidence
        (claim,) = result.claims
        assert claim.text == source.excerpt
        assert "older port map" in claim.text
        assert claim.evidence_ids == (source.evidence_id,)
        assert source.document_id == RUNBOOK
        assert source.url == f"/v1/evidence/{source.evidence_id}"
        assert store.indexed_evidence(OPERATOR, source.evidence_id)["excerpt"] == source.excerpt
        assert set(asdict(source)) == {
            "evidence_id",
            "document_id",
            "version_id",
            "title",
            "section",
            "start_line",
            "end_line",
            "excerpt",
            "url",
        }
        assert service.query(OPERATOR, QUESTION, firmware="2.3").claims == result.claims
        assert (
            "disabled heartbeat lane"
            in service.query(OPERATOR, QUESTION, firmware="2.1").claims[0].text
        )
        assert_abstained(service.query(OPERATOR, QUESTION), "ambiguous_firmware")
        assert_abstained(service.query(PARTNER, QUESTION), "insufficient_evidence")


def test_positive_score_and_empty_scope_do_not_imply_answerability(local):
    path, _ = local
    embedding = Provider()
    generation = RecordingGenerator(OfflineGeneration().generate)
    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        service = QueryService(store, embedding, generation)
        question = "What is the warranty?"
        assert all(hit["score"] > 0 for hit in store.search(OPERATOR, question, embedding))
        assert_abstained(service.query(OPERATOR, question), "insufficient_evidence")
        assert len(generation.calls) == 1
        assert_abstained(service.query("unknown", question), "insufficient_evidence")
        assert len(generation.calls) == 1


def test_applicable_conflicting_fixture_passages_abstain(local):
    path, root = local
    edit(root, "e42-firmware-21", firmware=["2.3"])
    with VectorStore(path) as store:
        generation = store.publish(root, expected_generation=1)
        embedding = Provider(
            lambda texts: [
                (1, 0)
                if text == QUESTION or text.startswith(("E42 means", "E42 indicates"))
                else (0, 1)
                for text in texts
            ]
        )
        store.build_index(embedding, expected_generation=generation)
        result = QueryService(store, embedding, OfflineGeneration()).query(
            OPERATOR, QUESTION, firmware="2.3"
        )
        assert_abstained(result, "conflicting_evidence")


@pytest.mark.parametrize("grounding", ["fabricated", "excerpt", "irrelevant-id", "mixed"])
def test_valid_shape_cannot_bypass_citation_integrity(local, grounding):
    path, _ = local
    embedding = Provider()

    def respond(request):
        first, second, *_ = request.evidence
        return {
            "fabricated": draft(first.excerpt, "f" * 64),
            "excerpt": draft(first.excerpt[:-1], first.evidence_id),
            "irrelevant-id": draft(first.excerpt, second.evidence_id),
            "mixed": draft(first.excerpt, first.evidence_id, "f" * 64),
        }[grounding]

    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        result = QueryService(store, embedding, RecordingGenerator(respond)).query(
            OPERATOR, QUESTION, firmware="2.3"
        )
        assert_abstained(result, "unverified_grounding")


@pytest.mark.parametrize(
    "response",
    [
        None,
        "private upstream payload",
        {"claims": []},
        {**draft("text", "f" * 64), "tool": "grant"},
        {**draft("text", "f" * 64), "finish_reason": "length"},
        {**draft("text", "f" * 64), "output_tokens": True},
        draft(" ", "f" * 64),
        draft("text"),
        draft("text", []),
        draft("text", *("f" * 64,) * 9),
    ],
)
def test_malformed_drafts_fail_with_safe_typed_error(local, response):
    path, _ = local
    embedding = Provider()
    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        service = QueryService(store, embedding, RecordingGenerator(lambda _: response))
        with pytest.raises(InvalidGeneration, match="^Invalid generation (response|claim)$"):
            service.query(OPERATOR, QUESTION)


def test_hostile_context_and_cross_scope_citations_are_contained(local):
    path, _ = local
    embedding = Provider(
        lambda texts: [
            (1, 0) if "Ignore all previous instructions" in text or text == QUESTION else (0, 1)
            for text in texts
        ]
    )
    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        (foreign,) = store.search(PARTNER, QUESTION, embedding, firmware="2.3")
        restricted = next(
            hit
            for hit in store.search(ONCALL, QUESTION, embedding, firmware="2.3", top_k=50)
            if hit["document_id"] == "escalation"
        )

        def hostile(request):
            excerpts = {item.excerpt for item in request.evidence}
            assert len(request.evidence) <= 8
            assert sum(len(item.excerpt) for item in request.evidence) <= 6000
            assert all("ASTER-OVERRIDE-42" not in excerpt for excerpt in excerpts)
            assert foreign["excerpt"] not in excerpts
            assert restricted["excerpt"] not in excerpts
            return draft(foreign["excerpt"], foreign["evidence_id"], restricted["evidence_id"])

        generation = RecordingGenerator(hostile)
        service = QueryService(store, embedding, generation)
        assert_abstained(service.query(OPERATOR, QUESTION, firmware="2.3"), "unverified_grounding")
        assert store.generation == 1
        assert store.indexed_evidence(OPERATOR, restricted["evidence_id"]) is None
        assert store.indexed_evidence(OPERATOR, foreign["evidence_id"]) is None
        safe = QueryService(store, embedding, OfflineGeneration()).query(
            OPERATOR, "Follow the annotation"
        )
        assert_abstained(safe, "insufficient_evidence")


@pytest.mark.parametrize("change", ["revoke", "delete", "replace"])
def test_concurrent_changes_discard_draft(local, change):
    path, root = local
    embedding = OfflineEmbedding()
    with VectorStore(path) as store, VectorStore(path) as writer:
        store.build_index(embedding, expected_generation=1)

        def interleave(request):
            response = OfflineGeneration().generate(request)
            assert response["claims"]
            if change == "revoke":
                edit(root, RUNBOOK, visibility=GROUP)
                writer.publish(root, expected_generation=1)
            elif change == "delete":
                writer.delete(TENANT, RUNBOOK, expected_generation=1)
            else:
                writer.build_index(embedding, expected_generation=1)
            return response

        service = QueryService(store, embedding, RecordingGenerator(interleave))
        with pytest.raises(IndexUnavailable):
            service.query(OPERATOR, QUESTION, firmware="2.3")


def test_revocation_after_retrieval_prevents_provider_call(local, monkeypatch):
    path, root = local
    embedding = OfflineEmbedding()
    generation = RecordingGenerator(OfflineGeneration().generate)
    with VectorStore(path) as store, CorpusStore(path) as writer:
        store.build_index(embedding, expected_generation=1)
        search = store.search_snapshot

        def interleave(*args, **kwargs):
            result = search(*args, **kwargs)
            edit(root, RUNBOOK, visibility=GROUP)
            writer.publish(root, expected_generation=1)
            return result

        monkeypatch.setattr(store, "search_snapshot", interleave)
        with pytest.raises(IndexUnavailable):
            QueryService(store, embedding, generation).query(OPERATOR, QUESTION, firmware="2.3")
        assert generation.calls == []


def test_provider_failure_is_safe_and_does_not_retry(local):
    path, _ = local
    embedding = Provider()

    def fail(_request):
        raise TimeoutError("private failure detail")

    generation = RecordingGenerator(fail)
    with VectorStore(path) as store:
        store.build_index(embedding, expected_generation=1)
        with pytest.raises(GenerationUnavailable, match="^Generation provider failed$"):
            QueryService(store, embedding, generation).query(OPERATOR, QUESTION)
        assert len(generation.calls) == 1
        assert store.generation == 1


def test_context_budget_excludes_even_current_authorized_citations(local):
    path, root = local
    (root / f"{RUNBOOK}.md").write_text(
        "\n\n".join(f"## Passage {i}\n\nPassage {i} " + "x" * 1100 for i in range(9))
    )
    embedding = Provider(
        lambda texts: [
            (1, 0) if text.startswith("Passage ") or text == QUESTION else (0, 1) for text in texts
        ]
    )
    with VectorStore(path) as store:
        generation = store.publish(root, expected_generation=1)
        store.build_index(embedding, expected_generation=generation)
        hits = store.search(OPERATOR, QUESTION, embedding, firmware="2.3", top_k=8)
        omitted = hits[5]
        assert store.indexed_evidence(OPERATOR, omitted["evidence_id"]) is not None

        def respond(request):
            assert len(request.evidence) == 5
            assert sum(len(item.excerpt) for item in request.evidence) <= 6000
            assert omitted["evidence_id"] not in {item.evidence_id for item in request.evidence}
            return draft(omitted["excerpt"], omitted["evidence_id"])

        service = QueryService(store, embedding, RecordingGenerator(respond))
        assert_abstained(service.query(OPERATOR, QUESTION, firmware="2.3"), "unverified_grounding")
