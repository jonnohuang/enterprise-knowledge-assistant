import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from eka import development
from eka.development import DevelopmentTransport, DevelopmentUsage
from eka.development_quota import CONFIG_FILE, ProjectQuotas, pacific_day, token_reserve
from eka.egress import CampaignFailure

EMBED = "gemini-embedding-001"
FLASH = "gemini-3.1-flash-lite"
OTHER = "gemini-3.5-flash-lite"


class Clock:
    now = datetime(2027, 1, 2, 7, 58, tzinfo=timezone.utc).timestamp()

    def __init__(self):
        self.waits = []

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(development, "time", lambda: clock.now)
    monkeypatch.setattr(development, "monotonic", lambda: clock.now)
    monkeypatch.setattr(development, "sleep", clock.sleep)
    return clock


def configure(root, models, *, external=()):
    path = root / CONFIG_FILE
    path.write_text(json.dumps({"models": models, "external_usage": list(external)}))
    path.chmod(0o600)


def limits(rpd=10, rpm=5, input_tpm=100):
    return {"rpd": rpd, "rpm": rpm, "input_tpm": input_tpm}


def reserve(usage, clock, model=EMBED, tokens=4, timeout=120, guard=None):
    return usage.reserve(model, "embedContent", clock.now + timeout, guard, input_tokens=tokens)


def test_model_daily_limits_and_pacific_reset(tmp_path, clock):
    configure(tmp_path, {EMBED: limits(rpd=1), FLASH: limits(rpd=2)})
    usage = DevelopmentUsage(tmp_path)
    assert reserve(usage, clock) == 1
    assert reserve(usage, clock, FLASH) == 2
    restarted = DevelopmentUsage(tmp_path, require_existing=True)
    with pytest.raises(CampaignFailure) as denied:
        reserve(restarted, clock)
    assert denied.value.reason == "exhausted"
    assert reserve(restarted, clock, FLASH) == 3
    clock.now += 120
    assert reserve(restarted, clock) == 4
    with closing(usage.connect()) as db:
        assert db.execute("SELECT day, model FROM development_attempt ORDER BY id").fetchall() == [
            ("2027-01-01", EMBED),
            ("2027-01-01", FLASH),
            ("2027-01-01", FLASH),
            ("2027-01-02", EMBED),
        ]


def test_old_combined_ceiling_cannot_exhaust_an_available_model(tmp_path, clock):
    usage = DevelopmentUsage(tmp_path)
    with closing(usage.connect()) as db, db:
        db.executemany(
            """INSERT INTO development_attempt(day, started, model, method, outcome)
               VALUES (?, ?, ?, 'generateContent', 'ok')""",
            [(pacific_day(clock.now), clock.now - 120, FLASH)] * 300,
        )
    assert reserve(usage, clock) == 301
    with closing(usage.connect()) as db:
        assert db.execute("SELECT count(*) FROM development_attempt").fetchone()[0] == 301


def test_lowered_shared_override_applies_to_existing_worker(tmp_path, clock):
    usage = DevelopmentUsage(tmp_path)
    assert reserve(usage, clock) == 1
    configure(tmp_path, {EMBED: limits(rpd=1)})
    with pytest.raises(CampaignFailure) as denied:
        reserve(usage, clock)
    assert denied.value.reason == "exhausted"


def test_default_model_spacing_uses_each_models_rpm(tmp_path, clock):
    usage = DevelopmentUsage(tmp_path)
    assert reserve(usage, clock, FLASH) == 1
    assert reserve(usage, clock, EMBED) == 2
    assert reserve(usage, clock, EMBED) == 3
    assert reserve(usage, clock, FLASH) == 4
    assert clock.waits == pytest.approx([0.6, 3.4])


@pytest.mark.parametrize(("rpm", "tpm", "tokens"), [(1, 100, 4), (10, 7, 4)])
def test_rolling_model_minute_budget_waits_without_disabling_other_model(
    tmp_path, clock, rpm, tpm, tokens
):
    configure(tmp_path, {EMBED: limits(rpm=rpm, input_tpm=tpm)})
    usage = DevelopmentUsage(tmp_path)
    assert reserve(usage, clock, tokens=tokens) == 1
    assert reserve(usage, clock, FLASH) == 2
    with pytest.raises(CampaignFailure) as denied:
        reserve(usage, clock, tokens=tokens, timeout=10)
    assert denied.value.reason == "timeout"
    seen = []
    start = clock.now
    assert reserve(usage, clock, tokens=tokens, guard=lambda: seen.append(clock.now)) == 3
    assert clock.waits == [60]
    assert seen == [start + 60]


def test_external_usage_counts_against_daily_requests_and_minute_tokens(tmp_path, clock):
    finish = datetime.fromtimestamp(clock.now, timezone.utc)
    configure(
        tmp_path,
        {EMBED: limits(rpd=3, input_tpm=10)},
        external=[
            {
                "model": EMBED,
                "at": (finish - timedelta(seconds=5)).isoformat(),
                "requests": 2,
                "input_tokens": 8,
            },
        ],
    )
    usage = DevelopmentUsage(tmp_path)
    start = clock.now
    assert reserve(usage, clock) == 1
    assert clock.now - start == 55
    with pytest.raises(CampaignFailure) as denied:
        reserve(usage, clock)
    assert denied.value.reason == "exhausted"
    with closing(usage.connect()) as db:
        status = ProjectQuotas.load(tmp_path).daily_snapshot(db, EMBED, clock.now)
    assert status["remaining"] == 0
    assert status["external_attempts"] == 2
    assert status["local_attempts"] == 1


def test_legacy_reservations_survive_schema_upgrade(tmp_path, clock):
    configure(tmp_path, {EMBED: limits(input_tpm=100)})
    original = DevelopmentUsage(tmp_path)
    with closing(original.connect()) as db, db:
        db.execute("DROP TABLE development_input_reservation")
        db.execute("DROP INDEX development_attempt_model_started")
        db.execute(
            """INSERT INTO development_attempt(day, started, model, method, outcome)
               VALUES (?, ?, ?, 'embedContent', 'ok')""",
            (pacific_day(clock.now), clock.now - 30, EMBED),
        )
        before = db.execute("SELECT * FROM development_attempt").fetchall()
    restarted = DevelopmentUsage(tmp_path, require_existing=True)
    assert reserve(restarted, clock) == 2
    assert clock.waits == [30]
    with closing(restarted.connect()) as db:
        assert db.execute("SELECT * FROM development_attempt WHERE id = 1").fetchall() == before
        assert db.execute("SELECT * FROM development_input_reservation").fetchall() == [(2, 4)]


def test_provider_reported_tokens_above_reservation_hold_minute_capacity(tmp_path, clock):
    configure(tmp_path, {EMBED: limits(input_tpm=10)})
    usage = DevelopmentUsage(tmp_path)
    attempt = reserve(usage, clock, tokens=4)
    usage.finish(attempt, clock.now, 200, "ok", {}, (9, None), None)
    assert reserve(usage, clock, tokens=2) == 2
    assert clock.waits == [60]
    assert token_reserve(None) == 0
    assert token_reserve("é") > token_reserve("e")


def test_unconfigured_models_and_unverified_overrides_fail_before_dispatch(tmp_path, clock):
    usage = DevelopmentUsage(tmp_path)
    wires = []
    transport = DevelopmentTransport(usage, lambda *args: wires.append(args), OTHER)
    with pytest.raises(CampaignFailure) as denied:
        transport.probe()
    assert denied.value.reason == "quota_unconfigured"
    assert wires == []
    configure(tmp_path, {OTHER: limits()})
    with pytest.raises(ValueError, match="project-console"):
        ProjectQuotas.load(tmp_path)
    configure(
        tmp_path,
        {
            OTHER: {
                **limits(),
                "source": "project_console",
                "reference": "Synthetic operator capture",
            }
        },
    )
    with closing(usage.connect()) as db:
        status = ProjectQuotas.load(tmp_path).daily_snapshot(db, OTHER, clock.now)
    assert status["limits"]["source"] == "project_console"
    assert status["remaining"] == 10
