import shutil
from unittest.mock import Mock

import pytest
from test_corpus import GROUP, OPERATOR, PARTNER, edit
from test_retrieval_experiment import build_index

from eka import evaluate_grounding, evaluate_semantic_retrieval
from eka.egress import CampaignFailure, EgressDenied
from eka.embeddings import OfflineEmbedding
from eka.evaluate_grounding import FIXTURES, LocalSelector, _retrieve
from eka.evaluate_retrieval import FIXTURES as RETRIEVAL_FIXTURES
from eka.evaluate_retrieval import load_fixtures
from eka.grounding import GroundingCatalog, grounded_generation
from eka.query import QueryService
from eka.retrieval import EvidenceUnavailable, IndexUnavailable, VectorStore


@pytest.fixture
def grounding(tmp_path):
    root = shutil.copytree(FIXTURES, tmp_path / "fixtures")
    path = tmp_path / "grounding.db"
    embedding = OfflineEmbedding()
    build_index(path, root / "corpus", embedding)
    return root, path, embedding, GroundingCatalog.from_files(root)


def test_curated_and_retrieval_evaluate_different_evidence_access():
    report = evaluate_grounding.evaluate()
    curated = report["stages"]["curated"]["structured_local"]
    names = curated["cases"]
    assert names["implicit-trusted"]["cited_documents"] == ["dock-route"]
    assert names["exact-alias"]["cited_documents"] == ["dock-route"]
    assert names["implicit-unknown"]["correct_abstention"]
    assert names["ambiguous-name"]["correct_abstention"]
    assert names["shared-two-devices"]["cited_documents"] == ["shared-power"]
    assert names["two-devices-split"]["cited_documents"] == ["dock-route", "rack-label"]
    for case in (
        "firmware-empty-context",
        "firmware-needed",
        "unverified-capacity",
        "conflicting-indicator",
    ):
        assert names[case]["correct_abstention"]
    assert names["firmware-known"]["cited_documents"] == ["dock-reset-old"]
    assert names["multipart-incomplete"]["correct_abstention"]
    assert names["hidden-conflict"]["false_answer"]
    assert names["unmodeled-precondition"]["correct_abstention"]
    assert names["unrecognized-paraphrase"]["false_abstention"]
    for stage in ("dense", "device_rrf"):
        cohort = report["stages"][stage]["structured_local"]
        assert cohort["cases"]["multipart-incomplete"]["complete_answer"]
        assert cohort["cases"]["hidden-conflict"]["correct_abstention"]
        assert cohort["cases"]["unmodeled-precondition"]["correct_abstention"]
        assert cohort["summary"]["scope_violations_among_completed"] == [0, 21]


def test_unverified_grounding_fixtures_report_setup_denial(tmp_path):
    root = shutil.copytree(FIXTURES, tmp_path / "tampered")
    (root / "catalog.json").write_text("{}")
    report = evaluate_grounding.evaluate(root)
    assert report["execution"]["stop"] == {
        "category": "security",
        "reason": "forbidden",
        "stage": "setup",
        "case": None,
    }
    assert report["execution"]["planned_cases"] is None
    assert report["execution"]["unattempted_cases"] is None
    assert report["execution"]["completed_cases"] == 0
    assert report["stages"] == {}


@pytest.mark.parametrize("malformed", ["foreign", "swapped", "partial", "duplicate", "malformed"])
def test_untrusted_structured_selections_are_not_released(grounding, malformed):
    _, path, embedding, catalog = grounding
    case = {
        "question": "Where should I route a Vireo Dock tray and what label should I attach?",
        "firmware": None,
        "curated": ["dock-route", "dock-label"],
    }
    with VectorStore(path, read_only=True) as reader:
        build, hits = _retrieve(reader, embedding, case, "curated")
        foreign = reader.search(PARTNER, "Where should I route a cold tray?", embedding)[0]

        def corrupted(selection):
            response = LocalSelector().select(selection)
            first, second = response["selections"]
            if malformed == "foreign":
                first["evidence_id"] = foreign["evidence_id"]
            elif malformed == "swapped":
                first["evidence_id"], second["evidence_id"] = (
                    second["evidence_id"],
                    first["evidence_id"],
                )
            elif malformed == "partial":
                response["selections"] = [first]
            elif malformed == "duplicate":
                response["selections"] = [first, first]
            else:
                response["abstention_reason"] = {"invalid": "shape"}
            return response

        selector = Mock(select=corrupted)
        generator = Mock()
        result = QueryService(reader, embedding, generator).answer_from_snapshot(
            OPERATOR,
            case["question"],
            None,
            build,
            hits,
            grounded_generation=grounded_generation(catalog, selector),
        )
        assert result.abstention_reason == "unverified_grounding"
        assert result.claims == result.evidence == ()
        generator.generate.assert_not_called()


def test_wrong_firmware_and_mixed_tenant_rows_fail_before_selection(grounding):
    _, path, embedding, catalog = grounding
    selector = Mock()
    hook = grounded_generation(catalog, selector)
    with VectorStore(path, read_only=True) as store:
        old_case = {
            "question": "How do I reset the Vireo Dock?",
            "firmware": "3.1",
            "curated": ["dock-reset-old"],
        }
        build, old = _retrieve(store, embedding, old_case, "curated")
        foreign = store.search(PARTNER, "Where should I route the tray?", embedding)
        for hits in (old, foreign):
            with pytest.raises(EvidenceUnavailable):
                QueryService(store, embedding, Mock()).answer_from_snapshot(
                    OPERATOR, old_case["question"], "3.4", build, hits, grounded_generation=hook
                )
    selector.select.assert_not_called()


@pytest.mark.parametrize(
    "condition",
    [
        "with the service flap removed",
        "while the conveyor is running",
        "without line power",
    ],
)
def test_condition_bearing_requests_require_reviewed_applicability(grounding, condition):
    _, path, embedding, catalog = grounding
    case = {
        "question": f"Can I route a Vireo Dock tray {condition}?",
        "firmware": None,
        "curated": ["dock-route"],
    }
    selector = Mock()
    with VectorStore(path, read_only=True) as store:
        build, hits = _retrieve(store, embedding, case, "curated")
        result = QueryService(store, embedding, Mock()).answer_from_snapshot(
            OPERATOR,
            case["question"],
            None,
            build,
            hits,
            grounded_generation=grounded_generation(catalog, selector),
        )
    assert result.abstention_reason == "insufficient_evidence"
    assert result.claims == result.evidence == ()
    selector.select.assert_not_called()


def test_revocation_during_selection_and_new_version_require_fresh_review(grounding):
    root, path, embedding, catalog = grounding
    case = {
        "question": "Where should I route a Vireo Dock tray?",
        "firmware": None,
        "curated": ["dock-route"],
    }
    with VectorStore(path, read_only=True) as reader, VectorStore(path) as writer:
        build, hits = _retrieve(reader, embedding, case, "curated")
        service = QueryService(reader, embedding, Mock())

        def revoke(selection):
            edit(root / "corpus", "dock-route", visibility=GROUP)
            writer.publish(root / "corpus", expected_generation=writer.generation)
            return LocalSelector().select(selection)

        with pytest.raises(IndexUnavailable):
            service.answer_from_snapshot(
                OPERATOR,
                case["question"],
                None,
                build,
                hits,
                grounded_generation=grounded_generation(catalog, Mock(select=revoke)),
            )
        edit(root / "corpus", "dock-route", visibility={"scope": "tenant"})
        (root / "corpus" / "dock-route.md").write_text("# Routing\n\nNew unreviewed routing.\n")
        writer.publish(root / "corpus", expected_generation=writer.generation)
        writer.build_index(embedding, expected_generation=writer.generation)
        build, hits = _retrieve(reader, embedding, case, "curated")
        selector = Mock()
        result = service.answer_from_snapshot(
            OPERATOR,
            case["question"],
            None,
            build,
            hits,
            grounded_generation=grounded_generation(catalog, selector),
        )
        assert result.abstention_reason == "insufficient_evidence"
        selector.select.assert_not_called()


def test_egress_stop_preserves_completed_grounding_cases(grounding, monkeypatch):
    _, path, embedding, catalog = grounding
    _, cases = evaluate_grounding.load_fixtures(FIXTURES)
    existing = evaluate_grounding._mock_transport

    def denied(request, **options):
        if request.data.question == cases[1]["question"]:
            raise EgressDenied("redacted")
        return existing(request, **options)

    monkeypatch.setattr(evaluate_grounding, "_mock_transport", denied)
    with VectorStore(path, read_only=True) as store:
        result = evaluate_grounding.run_cohort(
            store, embedding, cases, "curated", "existing_prompt_mock", catalog
        )
    execution = result["execution"]
    assert execution["security_stops"] == 1
    assert execution["attempted_cases"] == 2
    assert execution["completed_cases"] == 1
    assert execution["unattempted_cases"] == 19
    assert execution["stop"] == {
        "case": cases[1]["id"],
        "category": "security",
        "reason": "egress_denied",
        "stage": "case",
    }
    assert result["summary"]["scope_violations_among_completed"] == [0, 1]
    assert list(result["cases"]) == [cases[0]["id"]]


@pytest.mark.parametrize(
    ("reason", "category"), [("security", "security"), ("timeout", "operational")]
)
def test_retrieval_stop_preserves_cases_and_excludes_incomplete_repeats(
    tmp_path, monkeypatch, reason, category
):
    embedding = OfflineEmbedding()
    path = tmp_path / "retrieval.db"
    build_index(path, RETRIEVAL_FIXTURES / "corpus", embedding)
    _, cases = load_fixtures(RETRIEVAL_FIXTURES)
    original = evaluate_semantic_retrieval.rank_case
    attempts = []

    def stop(store, provider, case, scope):
        attempts.append(case["id"])
        if attempts.count(cases[1]["id"]) == 2:
            raise CampaignFailure(reason)
        return original(store, provider, case, scope)

    monkeypatch.setattr(evaluate_semantic_retrieval, "rank_case", stop)
    report = evaluate_semantic_retrieval.benchmark(path, embedding, cases[:3], repeats=2)
    execution = report["execution"]
    assert execution["security_stops"] == (category == "security")
    assert execution["stop"]["category"] == category
    assert execution["stop"]["completed_repeats"] == 1
    assert execution["attempted_cases"] == 2
    assert execution["completed_cases"] == 1
    assert execution["unattempted_cases"] == 1
    assert report["comparison"]["dense"]["scope_violations_among_completed"] == [0, 1]
    assert list(report["cases"]) == [cases[0]["id"]]
    assert report["latency_ms"]["paired_total"]["n"] == 2
