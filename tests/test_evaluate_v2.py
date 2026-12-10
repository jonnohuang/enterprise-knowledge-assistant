import shutil

import pytest

from eka.evaluate_v2 import FIXTURES, SPLITS, evaluate
from eka.retrieval import VectorStore


def test_curated_generation_is_independent_of_retrieval(monkeypatch):
    expected = evaluate()
    monkeypatch.setattr(VectorStore, "search", lambda *args, **kwargs: [])
    without_retrieval = evaluate()
    for split in SPLITS:
        assert expected[split]["retrieval"]["macro_recall_at_5"] == [2, 2]
        assert without_retrieval[split]["retrieval"]["macro_recall_at_5"] == [0, 2]
        assert (
            without_retrieval[split]["curated_generation"] == expected[split]["curated_generation"]
        )
        assert expected[split]["curated_generation"]["scripted_correctness"] == [2, 2]
        assert expected[split]["curated_generation"]["abstention_recall"] == [2, 2]
        assert expected[split]["retrieval"]["forbidden_scope_cases"] == [0, 4]


def test_v2_rejects_fixture_drift(tmp_path):
    root = shutil.copytree(FIXTURES, tmp_path / "v2")
    with (root / "holdout.jsonl").open("a") as file:
        file.write("\n")
    with pytest.raises(ValueError, match="fixture checksum mismatch"):
        evaluate(root)
