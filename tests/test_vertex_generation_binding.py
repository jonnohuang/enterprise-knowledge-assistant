"""New first-authorized-response checks using disposable accounting and a synthetic wire."""

from contextlib import closing
from time import time
from types import SimpleNamespace

import pytest

from src.eka import development_spend as spend
from src.eka.development import DevelopmentUsage
from src.eka.egress import CampaignFailure
from src.eka.framework_gemini import PAID_LINK_SCHEMA
from src.eka.framework_pipeline import frame_json
from src.eka.framework_vertex import PaidVertexWire
from src.eka.knowledge import ROUTINE

REFERENCE = "customer-framework-version-fixture"
VERSION = ROUTINE + "-001"


@pytest.fixture
def usage(tmp_path):
    usage = DevelopmentUsage(tmp_path / "paid")
    with closing(usage.connect()) as db, db:
        db.executescript(PAID_LINK_SCHEMA)
        db.execute("INSERT INTO development_spending_window VALUES (1, ?)", (spend.WINDOW,))
        db.execute("INSERT INTO development_spend_approval VALUES (?, 'test')", (REFERENCE,))
        db.execute("INSERT INTO framework_paid_lease VALUES (?, 'test')", (REFERENCE,))
    return usage


def register_generation(usage, attempt):
    with closing(usage.connect()) as db, db:
        db.execute(
            """INSERT INTO development_attempt (id,day,started,model,method)
               VALUES (?, 'fixture', 0, ?, 'generateContent')""",
            (attempt, ROUTINE),
        )
        db.execute(
            "INSERT INTO development_spend VALUES (?, 100, 100, 385000, 385000, NULL, NULL)",
            (attempt,),
        )
        db.execute("INSERT INTO development_spend_rates VALUES (?, 550, 3300)", (attempt,))
        db.execute(
            "INSERT INTO framework_paid_link VALUES (?,?,?,?,?,?,?,'started')",
            (attempt, REFERENCE, attempt, str(attempt), "generation", "test", "test"),
        )


def fixture_wire(usage, model_version=None):
    wire = object.__new__(PaidVertexWire)
    wire.scope = SimpleNamespace(
        reference=REFERENCE, model_version=model_version, expires_at=time() + 15
    )
    wire.usage = usage
    wire.active = lambda: None
    wire._bound_request = lambda *_: None
    return wire


def send(wire, attempt, reply, pending=lambda: None):
    def result():
        pending()
        return 200, frame_json(
            {
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 14,
                },
                **reply,
            }
        )

    wire.start = lambda *_: SimpleNamespace(finish=result)
    return wire.send(
        attempt, "synthetic", "{}", float("inf"), SimpleNamespace(stage="generation"), None
    )


def assert_denied(wire):
    with closing(wire.usage.connect()) as db, pytest.raises(CampaignFailure) as failure:
        wire._check_generation_admission(db)
    assert failure.value.reason == "protocol"


def test_first_version_commits_with_spend_before_return_and_survives_restart(usage):
    first = fixture_wire(usage)
    with closing(usage.connect()) as db:
        first._check_generation_admission(db)
    register_generation(usage, 1)
    assert send(first, 1, {"modelVersion": VERSION}, lambda: assert_denied(first))[0] == 200

    later = fixture_wire(usage)
    with closing(usage.connect()) as db:
        assert db.execute(
            "SELECT a.version, a.outcome, s.accounted FROM development_attempt a JOIN development_spend s ON a.id=s.attempt_id"
        ).fetchone() == (VERSION, "ok", 18_700)
        later._check_generation_admission(db)

    register_generation(usage, 2)
    assert send(later, 2, {"modelVersion": VERSION})[0] == 200
    register_generation(usage, 3)
    with pytest.raises(CampaignFailure) as failure:
        send(later, 3, {"modelVersion": ROUTINE + "-002"})
    assert failure.value.reason == "protocol"
    assert_denied(fixture_wire(usage))
    with closing(usage.connect()) as db:
        assert db.execute(
            "SELECT version, outcome FROM development_attempt ORDER BY id"
        ).fetchall() == [
            (VERSION, "ok"),
            (VERSION, "ok"),
            (None, "protocol"),
        ]


@pytest.mark.parametrize("reply", [{}, {"modelVersion": 1}, {"modelVersion": "unrelated-001"}])
def test_missing_malformed_and_unacceptable_first_version_block_further_generation(usage, reply):
    wire = fixture_wire(usage)
    register_generation(usage, 1)
    with pytest.raises(CampaignFailure) as failure:
        send(wire, 1, reply)
    assert failure.value.reason == "protocol"
    with closing(usage.connect()) as db:
        assert db.execute("SELECT version, outcome FROM development_attempt").fetchone() == (
            None,
            "protocol",
        )
    assert_denied(fixture_wire(usage))


def test_explicit_version_is_still_required_when_scope_pins_it(usage):
    wire = fixture_wire(usage, model_version=VERSION)
    register_generation(usage, 1)
    with pytest.raises(CampaignFailure) as failure:
        send(wire, 1, {"modelVersion": ROUTINE})
    assert failure.value.reason == "protocol"


@pytest.mark.parametrize(
    ("name", "floor"),
    (
        ("embedding_input_rate", 300),
        ("generation_input_rate", 550),
        ("generation_output_rate", 3300),
    ),
)
def test_vertex_grant_enforces_each_reservation_floor(name, floor):
    from pydantic import TypeAdapter, ValidationError

    from src.eka.framework_vertex import VertexScope

    validator = TypeAdapter(VertexScope.model_fields[name].rebuild_annotation())
    assert validator.validate_python(floor) == floor
    with pytest.raises(ValidationError, match=f"greater than or equal to {floor}"):
        validator.validate_python(floor - 1)
