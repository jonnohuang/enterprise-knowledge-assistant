from eka.evaluate_retrieval import load_fixtures
from eka.portfolio_evaluation import HOLDOUT, HOLDOUT_DIGEST, _report_stats


def test_frozen_portfolio_fixture_has_both_outcomes_and_disjoint_families():
    digest, cases = load_fixtures(HOLDOUT, "holdout.jsonl")
    assert digest == HOLDOUT_DIGEST
    assert len({case["id"] for case in cases}) == 16
    assert sum(bool(case["required_groups"]) for case in cases) == 8
    assert {case["source_family"] for case in cases} == {"cel", "cor"}
    assert all(bool(case["required_groups"]) == (case["expected_reason"] is None) for case in cases)


def test_runtime_errors_do_not_pass_answer_or_abstention_gates():
    results = {
        "answerable": {"error": "timeout", "required": 1, "found": 1, "elapsed": 1},
        "unanswerable": {
            "error": "quota",
            "required": 0,
            "found": 0,
            "expected_reason": "insufficient_evidence",
            "elapsed": 1,
        },
    }
    report = _report_stats(results)
    assert report["complete_answers"] == [0, 1]
    assert report["abstained_unanswerable"] == [0, 1]
    assert report["completed_cases"] == 0
