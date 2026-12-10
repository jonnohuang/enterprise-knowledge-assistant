"""Measure transient FTS5 construction and top-five query cost on synthetic excerpts."""

import json
import platform
import sqlite3
from time import perf_counter_ns

from .evaluate_semantic_retrieval import latency
from .retrieval import _sparse_index, _sparse_matches

SIZES = (25, 250, 2_500, 10_000)
REPEATS = 7
_DEVICES = ("Cedar", "Hawthorn", "Juniper", "Maple", "Rowan")
_PROCEDURES = ("inspect", "release", "park", "reconnect", "replace")


def synthetic_chunks(size):
    return [
        (
            f"{index:05}",
            f"{_DEVICES[index % len(_DEVICES)]} sorter. For signal CX-{index % 79}.{index % 7}, "
            f"{_PROCEDURES[index % len(_PROCEDURES)]} the feed collar after shutdown. "
            "Record the inspection time, carriage position and technician initials on the service log.",
        )
        for index in range(size)
    ]


def measure(size):
    chunks = synthetic_chunks(size)
    construction, query = [], []
    for sample in range(REPEATS + 1):
        start = perf_counter_ns()
        with _sparse_index(chunks) as index:
            built = perf_counter_ns()
            matches = _sparse_matches(index, '"Rowan" OR "CX-12.3" OR "collar"', 5)
            complete = perf_counter_ns()
            pages = index.execute("PRAGMA page_count").fetchone()[0]
            page_size = index.execute("PRAGMA page_size").fetchone()[0]
            assert len(matches) == 5
        if sample:
            construction.append(built - start)
            query.append(complete - built)
    return {
        "chunks": size,
        "source_utf8_bytes": sum(len(text.encode()) for _, text in chunks),
        "sqlite_page_bytes": pages * page_size,
        "construction_ms": latency(construction),
        "match_top_5_ms": latency(query),
    }


def main():
    print(
        json.dumps(
            {
                "schema": "eka-fts5-transient-scaling-r1",
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "machine": platform.machine(),
                "runs": [measure(size) for size in SIZES],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
