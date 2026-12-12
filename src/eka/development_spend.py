"""Cumulative reservation policy for the owner-authorized Tier 1 window."""

import json
import os
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .development_quota import CONFIG_FILE
from .egress import CampaignFailure
from .hosted import MAX_OUTPUT_TOKENS

WINDOW = "eka-portfolio-2026-12-11"
START = datetime.fromisoformat("2026-12-11T10:44:00-08:00").timestamp()
END = datetime.fromisoformat("2026-12-12T14:00:00-08:00").timestamp()
CAP_NANO_USD = 5_000_000_000
# Deliberately high planning ceilings, not provider tariffs. USD per million tokens:
# 10 input and 20 output across the selected text-only models.
INPUT_RATE = 10_000
OUTPUT_RATE = 20_000
MAX_MODEL_OUTPUT = 65_536
MODELS = {
    "gemini-embedding-001": (None, 3000, 1_000_000),
    "gemini-3.1-flash-lite": (150_000, 4000, 4_000_000),
    "gemini-3.5-flash-lite": (150_000, 4000, 4_000_000),
    "gemini-3.8-flash": (10_000, 1000, 2_000_000),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS development_spending_window (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS development_billed_output_limit (
    model TEXT PRIMARY KEY,
    token_limit INTEGER NOT NULL CHECK (token_limit > 0)
);
CREATE TABLE IF NOT EXISTS development_spend (
    attempt_id INTEGER PRIMARY KEY REFERENCES development_attempt(id),
    input_limit INTEGER NOT NULL,
    output_limit INTEGER NOT NULL,
    reserved INTEGER NOT NULL,
    accounted INTEGER NOT NULL,
    reported_input INTEGER,
    reported_output INTEGER
);
"""


def active(db):
    row = db.execute("SELECT label FROM development_spending_window WHERE id=1").fetchone()
    if row is not None and row[0] != WINDOW:
        raise CampaignFailure("spend_policy")
    return row is not None


def check_time(now, *, authorized_end=None):
    end = END if authorized_end is None else authorized_end
    if not START <= now < end:
        raise CampaignFailure("spend_expired")
    return end - now


def planned_reservation(db, model, method, input_tokens, now, *, authorized_end=None):
    if not active(db):
        return None
    check_time(now, authorized_end=authorized_end)
    if model not in MODELS or method not in ("metadata", "generateContent", "embedContent"):
        raise CampaignFailure("spend_policy")
    if db.execute(
        """SELECT 1 FROM development_attempt a LEFT JOIN development_spend s
           ON s.attempt_id=a.id WHERE a.started>=? AND s.attempt_id IS NULL LIMIT 1""",
        (START,),
    ).fetchone():
        raise CampaignFailure("spend_unreconciled")
    output = 0
    if method == "generateContent":
        row = db.execute(
            "SELECT token_limit FROM development_billed_output_limit WHERE model=?", (model,)
        ).fetchone()
        if row is None or not 1 <= row[0] <= MAX_MODEL_OUTPUT:
            raise CampaignFailure("spend_model_unverified")
        # Reserve the entire model output limit for possible thinking plus the
        # requested visible maximum. Do not infer a ceiling from MINIMAL.
        output = row[0] + MAX_OUTPUT_TOKENS
    reserved = cost(input_tokens, output)
    used = db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0]
    if used + reserved > CAP_NANO_USD:
        raise CampaignFailure("spend_limit")
    return input_tokens, output, reserved, reserved


def cost(inputs, outputs):
    return inputs * INPUT_RATE + outputs * OUTPUT_RATE


def settle(db, attempt, reported):
    row = db.execute(
        "SELECT input_limit,output_limit,reserved FROM development_spend WHERE attempt_id=?",
        (attempt,),
    ).fetchone()
    if row is None or reported is None:
        return
    inputs, outputs = reported
    estimate = cost(inputs, outputs)
    # An unexpected count keeps the original hold and stops future reservations.
    exceeds = inputs > row[0] or outputs > row[1]
    db.execute(
        """UPDATE development_spend SET accounted=?, reported_input=?, reported_output=?
           WHERE attempt_id=?""",
        (max(estimate, row[2]) if exceeds else estimate, inputs, outputs, attempt),
    )
    if exceeds:
        db.execute("UPDATE development_spending_window SET label='usage_exceeded' WHERE id=1")


def read_usage(body, embedding):
    usage = body.get("usageMetadata") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return None
    inputs = usage.get("promptTokenCount")
    output = 0 if embedding else usage.get("candidatesTokenCount")
    thinking = 0 if embedding else usage.get("thoughtsTokenCount", 0)
    if any(type(value) is not int or value < 0 for value in (inputs, output, thinking)):
        return None
    if not embedding and usage.get("totalTokenCount") != inputs + output + thinking:
        return None
    return inputs, output + thinking


def activate(directory):
    from .development import DevelopmentUsage

    usage = DevelopmentUsage(directory, require_existing=True)
    with usage.exclusive(), closing(usage.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        active(db)
        if db.execute(
            """SELECT 1 FROM development_attempt a LEFT JOIN development_spend s
               ON s.attempt_id=a.id WHERE a.started>=? AND s.attempt_id IS NULL LIMIT 1""",
            (START,),
        ).fetchone():
            raise CampaignFailure("spend_unreconciled")
        db.execute("INSERT OR IGNORE INTO development_spending_window VALUES (1,?)", (WINDOW,))
    path = Path(directory) / CONFIG_FILE
    data = (
        json.dumps(
            {
                "models": {
                    model: dict(
                        zip(("rpd", "rpm", "input_tpm"), limits, strict=True),
                        source="project_console",
                        reference="Owner Tier 1 direction 2026-12-11",
                    )
                    for model, limits in MODELS.items()
                }
            },
            indent=2,
        )
        + "\n"
    )
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        if path.is_symlink() or path.read_text() != data:
            raise ValueError("Review the existing quota configuration before activation") from None
    else:
        with os.fdopen(fd, "w") as file:
            file.write(data)


def main():
    import argparse
    from time import time

    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    check_time(time())
    activate(Path.home() / ".local/share/eka/eka23-development")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
