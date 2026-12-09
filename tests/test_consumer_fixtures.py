"""Exercise HTTP v1 fixtures without importing the EKA application or models."""

import json
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request
from uuid import UUID

import pytest

FIXTURES = json.loads((Path(__file__).parent / "fixtures/http-v1.json").read_text())


@pytest.mark.parametrize(
    ("case", "outcome"),
    [
        ("answered", "review_citations"),
        ("abstained", "manual_review"),
        ("validation_error", "invalid_request"),
        ("denial", "manual_review"),
        ("missing_evidence", "manual_review"),
        ("retryable_failure", "bounded_retry"),
    ],
)
def test_independent_mock_client(case, outcome):
    fixture = FIXTURES[case]
    example = fixture["request"]
    request = Request(
        "https://eka.example.invalid" + example["path"],
        data=json.dumps(example["json"]).encode() if "json" in example else None,
        method=example["method"],
    )

    def mock_open(request, timeout):
        assert request.selector == example["path"]
        assert request.method == example["method"]
        assert timeout > 0
        reply = fixture["response"]
        stream = BytesIO(json.dumps(reply["json"]).encode())
        if reply["status"] >= 400:
            raise HTTPError(request.full_url, reply["status"], "", reply["headers"], stream)
        stream.status, stream.headers = reply["status"], reply["headers"]
        return stream

    try:
        response = mock_open(request, timeout=5)
    except HTTPError as exc:
        response = exc

    with response:
        payload = json.load(response)
        assert UUID(payload["request_id"]).version == 4
        assert response.headers["Cache-Control"] == "no-store"

        if response.status == 200 and payload["status"] == "answered":
            by_id = {item["evidence_id"]: item for item in payload["evidence"]}
            assert payload["claims"] and payload["abstention_reason"] is None
            for claim in payload["claims"]:
                assert claim["evidence_ids"]
                for key in claim["evidence_ids"]:
                    item = by_id[key]
                    assert item["version_id"] and item["url"] == f"/v1/evidence/{key}"
            actual = "review_citations"
        elif response.status == 200:
            assert payload["status"] == "abstained"
            assert payload["abstention_reason"] and payload["claims"] == payload["evidence"] == []
            actual = "manual_review"
        else:
            code = payload["error"]["code"]
            assert payload["error"]["message"]
            if response.status == 503 and int(response.headers["Retry-After"]) < 5:
                assert code == "unavailable"
                actual = "bounded_retry"
            elif response.status == 422:
                actual = code
            else:
                assert code in {"forbidden", "evidence_unavailable"}
                actual = "manual_review"

    assert actual == outcome
