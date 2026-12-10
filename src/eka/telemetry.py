"""Local structured events. Call sites supply only server-generated fields."""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

request_id: ContextVar[str | None] = ContextVar("eka_request_id", default=None)
logger = logging.getLogger("eka.runtime")


def event(name: str, **fields: str | int | None):
    correlation = request_id.get()
    if correlation is not None:
        logger.info(json.dumps({"event": name, "request_id": correlation, **fields}))


@contextmanager
def stage(name: str, **fields: str | int | None):
    started = monotonic()
    outcome = "ok"
    try:
        yield fields
    except Exception:
        outcome = "error"
        raise
    finally:
        event(name, elapsed_ms=round((monotonic() - started) * 1000), outcome=outcome, **fields)
