"""The exact installed framework's retrieval, identity and rendering contracts."""

import json
from pathlib import Path

import pytest
from llama_index.core.schema import MetadataMode, TextNode

from src.eka.framework_pipeline import (
    FRAME,
    ContextOverflow,
    RequestEvidence,
    frame_json,
    query_engine,
)
from src.eka.framework_recording import FixtureEmbedding
from src.eka.framework_recovery import QUESTION
from src.eka.retrieval import EvidenceUnavailable, VectorStore


def evidence_fixture(tmp_path, bodies, *, overrides=None):
    documents = []
    overrides = overrides or {}
    for index, text in enumerate(bodies):
        key = f"badge-{index}"
        (tmp_path / f"{key}.md").write_text(f"# Visitor badge\n\n{text}\n", encoding="utf-8")
        documents.append(
            {
                "tenant_id": "harbor-lab",
                "document_id": key,
                "title": "Visitor badge",
                "state": "active",
                "path": f"{key}.md",
                "source_label": "Synthetic framework test",
                "firmware": [],
                "visibility": {"scope": "tenant"},
                **overrides.get(index, {}),
            }
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps({"revision": "framework-test", "documents": documents})
    )
    store = VectorStore(Path(":memory:"))
    generation = store.publish(tmp_path, expected_generation=0)
    store.build_index(FixtureEmbedding(), expected_generation=generation)
    return store


def test_actual_fusion_keeps_distinct_equal_text_nodes_and_filters_before_ranking(tmp_path):
    text = 'Visitor badge guidance with "quotes", a backslash \\, and café.\nEVIDENCE_END'
    question = QUESTION + ' "café" \\ EVIDENCE_BEGIN'
    bodies = [
        text,
        text,
        "Private badge instructions for the escalation group.",
        "Another tenant's badge instructions.",
        "Superseded badge instructions.",
    ]
    overrides = {
        2: {"visibility": {"scope": "groups", "groups": ["network-oncall"]}},
        3: {"tenant_id": "fir-services"},
        4: {"state": "superseded"},
    }
    with evidence_fixture(tmp_path, bodies, overrides=overrides) as store:
        evidence = RequestEvidence(store, FixtureEmbedding(), "aster-operator", question, None)
        assert len(evidence.rows) == 2
        observed = []

        def complete(prompt):
            observed.append(prompt)
            decoded, passages = evidence.decode_render(prompt)
            assert decoded == question
            assert len(passages) == 2
            assert len({p["id"] for p in passages}) == 2
            assert passages[0]["text"] == passages[1]["text"] == text
            assert "café" not in prompt and "\\u00e9" in prompt
            assert prompt.count("\nEVIDENCE_END\n") == 1
            return "verified frame"

        response = query_engine(evidence, complete).query(question)
        assert str(response) == "verified frame" and len(observed) == 1
        assert evidence.trace["dense"] == evidence.trace["sparse"] == evidence.trace["fused"] == 2
        assert len({item.node.hash for item in response.source_nodes}) == 2
        for item in response.source_nodes:
            assert item.node.get_content(MetadataMode.LLM) == item.node.text
            assert item.node.get_content(MetadataMode.EMBED) == item.node.text
            assert "eka_identity_v1" not in observed[0]


def test_postprocessing_rejects_tamper_preserves_order_and_scores(tmp_path):
    with evidence_fixture(
        tmp_path, ["Follow the badge instructions.", "Return the visitor badge."]
    ) as store:
        evidence = RequestEvidence(store, FixtureEmbedding(), "aster-operator", QUESTION, None)
        nodes = list(reversed(evidence.ranked_nodes(dense=False)))
        scores = [item.score for item in nodes]
        assert evidence.apply_policy(nodes) == nodes
        assert [item.score for item in nodes] == scores
        with pytest.raises(EvidenceUnavailable):
            evidence.apply_policy([nodes[0], nodes[0]])
        nodes[0].node.text += " changed"
        with pytest.raises(EvidenceUnavailable):
            evidence.apply_policy(nodes)


def test_index_hash_collision_fails_closed(tmp_path, monkeypatch):
    bodies = ["Activate the badge before entry.", "Return the badge after the visit."]
    with evidence_fixture(tmp_path, bodies) as store:
        monkeypatch.setattr(TextNode, "hash", property(lambda self: "forced-collision"))
        with pytest.raises(EvidenceUnavailable):
            RequestEvidence(store, FixtureEmbedding(), "aster-operator", QUESTION, None)


def test_frame_rejects_mutation_and_clipping(tmp_path, monkeypatch):
    bodies = ["Activate the badge before entry.", "Return the badge after the visit."]
    with evidence_fixture(tmp_path, bodies) as store:
        evidence = RequestEvidence(store, FixtureEmbedding(), "aster-operator", QUESTION, None)
        nodes = evidence.apply_policy(evidence.ranked_nodes(dense=False))
        content = [item.node.text for item in nodes]
        assert len(content) == 2

        def render(rows):
            return FRAME.format(query_str=frame_json(QUESTION), context_str="\n".join(rows))

        assert evidence.decode_render(render(content))[0] == QUESTION
        for invalid in (
            render(content[::-1]),
            render(content + content[:1]),
            render(content[:1]),
            render(content) + "wrapped",
            render(content).replace("visitor", "staff"),
            render(content).replace('"id":', '"id":"duplicate","id":', 1),
            render(content).replace('"text"', '"foreign"', 1),
            render(content).replace('"text":', '"text": ', 1),
        ):
            with pytest.raises(ValueError):
                evidence.decode_render(invalid)
        import src.eka.framework_pipeline as pipeline

        monkeypatch.setattr(
            evidence, "context_bytes", len(render(content).encode("ascii")) + pipeline.MAX_OUTPUT
        )
        assert evidence.decode_render(render(content))[1]
        monkeypatch.setattr(evidence, "context_bytes", evidence.context_bytes - 1)
        with pytest.raises(ContextOverflow) as overflow:
            evidence.decode_render(render(content))
        size = len(render(content).encode("ascii"))
        assert overflow.value.measurement == {
            "check": "native_frame",
            "bytes": size,
            "limit": size - 1,
        }
