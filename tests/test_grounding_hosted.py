import json
from contextlib import closing
from unittest.mock import Mock

from test_development import success

from eka import grounding_hosted
from eka.development import DevelopmentTransport, DevelopmentUsage
from eka.hosted import GENERATION_MODEL


def test_curated_hosted_comparison_checkpoints_and_reuses_outcomes(tmp_path, monkeypatch):
    monkeypatch.setattr(grounding_hosted.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(grounding_hosted, "PILOT", {"exact-alias", "multipart-incomplete"})
    shared = tmp_path / ".local/share/eka/eka23-development"
    usage = DevelopmentUsage(shared)
    checkpoint = shared / "pilot.json"
    requests = []

    def mock_wire(url, encoded, deadline):
        assert url.endswith(":generateContent")
        data = json.loads(encoded)
        payload = json.loads(data["contents"][0]["parts"][0]["text"])
        requests.append((data["systemInstruction"], payload))
        return success(url, encoded, deadline)

    def from_env(*, existing_state, expected_version, on_reservation):
        assert existing_state == shared
        return DevelopmentTransport(
            usage,
            mock_wire,
            GENERATION_MODEL,
            expected_version=expected_version,
            on_reservation=on_reservation,
        )

    setup = Mock(side_effect=from_env)
    monkeypatch.setattr(DevelopmentTransport, "from_env", setup)
    report = grounding_hosted.hosted_grounding("pilot", checkpoint)
    assert report["execution"]["completed_cases"] == 2
    assert report["provider_attempts"] == 4
    assert report["attempt_outcomes"] == {"ok": 4}
    assert report["summary"]["structured_local"]["false_answers"] == [0, 1]
    for first, second in (requests[:2], requests[2:]):
        assert first[0] != second[0]
        assert first[1] == second[1]
        assert len(first[1]["evidence"]) == 2
    assert "silver locker" not in str(requests)
    assert "quartz pod" not in str(requests)
    before = usage.path.read_bytes()
    replay = grounding_hosted.hosted_grounding("pilot", checkpoint)
    assert replay["cases"] == report["cases"]
    assert usage.path.read_bytes() == before
    setup.assert_called_once()
    with closing(usage.connect()) as db:
        assert db.execute("SELECT DISTINCT method, model FROM development_attempt").fetchall() == [
            ("generateContent", GENERATION_MODEL)
        ]
