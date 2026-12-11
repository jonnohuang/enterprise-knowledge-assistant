"""Quota settings and rolling-minute accounting for the standing Gemini project."""

import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from stat import S_IMODE, S_ISREG
from zoneinfo import ZoneInfo

from .egress import CampaignFailure
from .ingest import unique_keys

PACIFIC = ZoneInfo("America/Los_Angeles")
CONFIG_FILE = "development-quotas.json"
REQUEST_BYTES = 12_288
TOKEN_OVERHEAD = 256
LEGACY_TOKEN_RESERVE = REQUEST_BYTES + TOKEN_OVERHEAD


@dataclass(frozen=True, slots=True)
class ModelQuota:
    rpd: int | None
    rpm: int
    input_tpm: int
    source: str = "owner_supplied"
    reference: str | None = None

    def __post_init__(self):
        if (
            any(type(value) is not int or value <= 0 for value in (self.rpm, self.input_tpm))
            or (self.rpd is not None and (type(self.rpd) is not int or self.rpd <= 0))
            or self.source not in ("owner_supplied", "project_console")
            or (
                self.source == "project_console"
                and (type(self.reference) is not str or not self.reference.strip())
            )
            or (
                self.reference is not None
                and (type(self.reference) is not str or len(self.reference) > 200)
            )
        ):
            raise ValueError("Invalid Gemini model quota")


OWNER_QUOTAS = {
    "gemini-3.1-flash-lite": ModelQuota(500, 15, 250_000),
    "gemini-embedding-001": ModelQuota(1_000, 100, 30_000),
}
# The earlier project's all-keys snapshot gave no per-model split for the
# transition-day reserve. Charge that original reserve to each bucket on
# that Pacific day only. The snapshot predates the development ledger.
TRANSITION_DAY = "2026-12-10"
TRANSITION_RESERVE = 220


@dataclass(frozen=True, slots=True)
class ExternalUsage:
    model: str
    timestamp: float
    requests: int
    input_tokens: int

    @classmethod
    def from_row(cls, row):
        if (
            type(row) is not dict
            or row.keys() != {"model", "at", "requests", "input_tokens"}
            or type(row["at"]) is not str
        ):
            raise ValueError("Invalid external Gemini usage")
        instant = datetime.fromisoformat(row["at"])
        if (
            instant.tzinfo is None
            or not _valid_model(row["model"])
            or type(row["requests"]) is not int
            or row["requests"] <= 0
            or type(row["input_tokens"]) is not int
            or row["input_tokens"] < 0
        ):
            raise ValueError("Invalid external Gemini usage")
        return cls(row["model"], instant.timestamp(), row["requests"], row["input_tokens"])


def _valid_model(model):
    return type(model) is str and re.fullmatch(r"gemini-[a-z0-9.-]{1,60}", model) is not None


def pacific_day(timestamp):
    return datetime.fromtimestamp(timestamp, PACIFIC).date().isoformat()


class ProjectQuotas:
    def __init__(self, models=None, external=()):
        self.models = OWNER_QUOTAS if models is None else models
        self.external = external

    @classmethod
    def load(cls, directory):
        path = directory / CONFIG_FILE
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return cls()
        with os.fdopen(descriptor, "rb") as file:
            info = os.fstat(file.fileno())
            if (
                not S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or S_IMODE(info.st_mode) != 0o600
            ):
                raise ValueError("Gemini quota settings require an owner-only regular file")
            raw = file.read(32_769)
        if len(raw) > 32_768:
            raise ValueError("Gemini quota settings are too large")
        data = json.loads(raw, object_pairs_hook=unique_keys)
        if type(data) is not dict or data.keys() - {"models", "external_usage"}:
            raise ValueError("Invalid Gemini quota settings")
        overrides, external_rows = data.get("models", {}), data.get("external_usage", [])
        if type(overrides) is not dict or type(external_rows) is not list:
            raise ValueError("Invalid Gemini quota settings")
        models = dict(OWNER_QUOTAS)
        for name, values in overrides.items():
            if not _valid_model(name) or type(values) is not dict:
                raise ValueError("Invalid Gemini model name")
            quota = ModelQuota(**values)
            original = OWNER_QUOTAS.get(name)
            if quota.source == "owner_supplied" and (
                original is None
                or quota.rpd is None
                or quota.rpd > original.rpd
                or quota.rpm > original.rpm
                or quota.input_tpm > original.input_tpm
            ):
                raise ValueError("Additional or higher limits require project-console evidence")
            models[name] = quota
        external = tuple(ExternalUsage.from_row(row) for row in external_rows)
        if len(external) != len(set(external)) or any(row.model not in models for row in external):
            raise ValueError("Invalid external Gemini usage")
        return cls(models, external)

    def quota(self, model):
        if (quota := self.models.get(model)) is None:
            raise CampaignFailure("quota_unconfigured")
        return quota

    def daily_snapshot(self, db, model, now):
        quota = self.quota(model)
        day = pacific_day(now)
        local = db.execute(
            "SELECT COUNT(*) FROM development_attempt WHERE day = ? AND model = ?", (day, model)
        ).fetchone()[0]
        external = sum(
            row.requests
            for row in self.external
            if row.model == model and pacific_day(row.timestamp) == day
        )
        transition = TRANSITION_RESERVE if day == TRANSITION_DAY else 0
        return {
            "model": model,
            "day_pacific": day,
            "limits": asdict(quota),
            "local_attempts": local,
            "external_attempts": external,
            "transition_reserve": transition,
            "remaining": None
            if quota.rpd is None
            else max(0, quota.rpd - local - external - transition),
        }

    def wait_seconds(self, db, model, tokens, now):
        quota = self.quota(model)
        if tokens > quota.input_tpm:
            raise CampaignFailure("limit")
        if self.daily_snapshot(db, model, now)["remaining"] == 0:
            raise CampaignFailure("exhausted")
        active = db.execute(
            """SELECT a.started, 1,
                      max(coalesce(a.input_tokens, 0),
                          coalesce(r.input_tokens,
                              CASE WHEN a.method = 'metadata' THEN 0
                                   WHEN a.input_tokens IS NULL THEN ? ELSE 0 END))
               FROM development_attempt a
               LEFT JOIN development_input_reservation r ON r.attempt_id = a.id
               WHERE a.model = ? AND a.started > ?""",
            (LEGACY_TOKEN_RESERVE, model, now - 60),
        ).fetchall()
        active.extend(
            (row.timestamp, row.requests, row.input_tokens)
            for row in self.external
            if row.model == model and now - 60 < row.timestamp <= now
        )
        requests = 1 + sum(row[1] for row in active)
        budget = tokens + sum(row[2] for row in active)
        # Space starts even when the rolling window still has room. The
        # provider can throttle bursts below the operator's reference cap.
        delay = max((row[0] + 60 / quota.rpm - now for row in active), default=0.0)
        for at, count, used in sorted(active):
            if requests <= quota.rpm and budget <= quota.input_tpm:
                break
            requests -= count
            budget -= used
            delay = max(delay, at + 60 - now)
        return max(0.0, delay)


def token_reserve(encoded):
    """Reserve wire bytes plus a fixed framing allowance ahead of dispatch."""
    return 0 if encoded is None else len(encoded.encode("utf-8")) + TOKEN_OVERHEAD
