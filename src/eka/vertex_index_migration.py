"""One-time, bounded migration of the frozen corrective indexes to Vertex."""

import argparse
import json
import os
import re
import signal
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time
from types import SimpleNamespace

from . import development_spend as spend
from .anthropic_runtime import _sandbox_only
from .development import DevelopmentUsage
from .development_quota import token_reserve
from .egress import CampaignFailure
from .embeddings import normalize
from .framework_pipeline import frame_json, strict_json
from .framework_profiles import HOSTED_SHA256, INVENTORY, LOCK_SHA256, RELEASE_SHA256
from .framework_vertex import credential_handle, prediction
from .framework_vertex_index import LOCATION, PROFILE, PROJECT, REFERENCE
from .gemini_http import _curl_value, _sandbox_proxy, _start_bounded_request, check_curl
from .ingest import canonical_json, digest
from .knowledge import index_input_digest
from .knowledge_profiles import SOURCE_NOTICES, load_profiles
from .retrieval import VectorStore
from .safety import screen

MODEL = PROFILE.name
DIMENSION = PROFILE.dimension
MODEL_PATH = f"projects/{PROJECT}/locations/{LOCATION}/publishers/google/models/{MODEL}"
ENDPOINT = f"https://{LOCATION}-aiplatform.googleapis.com/v1/{MODEL_PATH}:predict"
MAX_ATTEMPTS = 4_147
MIGRATION_CAP = 3_000_000_000
CUMULATIVE_CAP = 10_000_000_000
REQUEST_SECONDS = 8
PACE_SECONDS = 4
MAX_LEASE_SECONDS = 15 * 3600

_SCHEMA = """
CREATE TABLE IF NOT EXISTS eka_vertex_migration_scope (
    reference TEXT PRIMARY KEY, binding TEXT NOT NULL,
    starts INTEGER NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS eka_vertex_migration_result (
    reference TEXT NOT NULL,
    profile TEXT NOT NULL,
    chunk_id TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    attempt_id INTEGER NOT NULL UNIQUE REFERENCES development_attempt(id),
    started INTEGER NOT NULL DEFAULT 0 CHECK (started IN (0,1)),
    model_version TEXT,
    vector TEXT,
    PRIMARY KEY (reference, profile, chunk_id)
);
"""


@dataclass(frozen=True)
class Input:
    profile: str
    chunk_id: str
    encoded: str

    @property
    def reserve(self):
        return token_reserve(self.encoded)

    @property
    def fingerprint(self):
        return sha256(self.encoded.encode("ascii")).hexdigest()


def hash_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def frozen_inputs(release, indexes):
    if hash_file(INVENTORY / "profiles.lock.json") != LOCK_SHA256:
        raise ValueError("The profile lock changed")
    profiles = load_profiles(release)
    inputs = []
    for name, profile in sorted(profiles.items()):
        indexed = indexes / name / "index.db"
        if (
            hash_file(indexed) != HOSTED_SHA256[name]
            or hash_file(profile.database) != RELEASE_SHA256[name]
        ):
            raise ValueError("Source release or index does not match the reviewed files")
        with VectorStore(indexed, read_only=True) as source:
            chunks = source.index_document_inputs()
        if index_input_digest(chunks) != profile.input_digest:
            raise ValueError("Migration input manifest differs from the profile lock")
        for chunk in sorted(chunks, key=lambda item: item.chunk_id):
            if screen(chunk.text):
                raise ValueError("An approved input failed the outbound safety screen")
            encoded = json.dumps(
                {
                    "instances": [{"content": chunk.text, "task_type": "RETRIEVAL_DOCUMENT"}],
                    "parameters": {"outputDimensionality": DIMENSION, "autoTruncate": False},
                },
                separators=(",", ":"),
                ensure_ascii=True,
                allow_nan=False,
            )
            item = Input(name, chunk.chunk_id, encoded)
            if item.reserve > 2048:
                raise ValueError("An input exceeds the conservative Vertex token bound")
            inputs.append(item)
    if len(inputs) != MAX_ATTEMPTS:
        raise ValueError("The approved migration requires exactly 4,147 inputs")
    return inputs


class MigrationUsage(DevelopmentUsage):
    def _wait_seconds(self, db, model, input_tokens, now):
        # This Vertex-only worker uses a fixed local pacing interval. Developer
        # API quota configuration does not describe this Vertex project.
        return 0


def plan(inputs, rate):
    total = sum(item.reserve for item in inputs)
    return {
        "requests": len(inputs),
        "input_reservation_tokens": total,
        "largest_input_reservation_tokens": max(item.reserve for item in inputs),
        "rate_nano_usd_per_token": rate,
        "max_rate_within_migration_cap": MIGRATION_CAP // total,
        "migration_reserved_nano_usd": total * rate,
        "serial_request_and_pacing_seconds": len(inputs) * (REQUEST_SECONDS + PACE_SECONDS),
        "absolute_lease_seconds": MAX_LEASE_SECONDS,
    }


def check_headroom(db, needed):
    if not spend.active(db):
        raise CampaignFailure("spend_policy")
    accounted = db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0]
    if accounted + needed + 1_000_000_000 > CUMULATIVE_CAP:
        raise CampaignFailure("spend_limit")


def budget_for(starts, expires, rate, tariff):
    return spend.CampaignBudget(REFERENCE, starts, expires, CUMULATIVE_CAP, rate, 500, 3000, tariff)


def prepare_lease(usage, identity, plan_result, rate, tariff):
    with usage.exclusive(), closing(usage.connect()) as db:
        db.executescript(_SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT binding, starts, expires FROM eka_vertex_migration_scope WHERE reference=?",
                (REFERENCE,),
            ).fetchone()
            if prior is None:
                starts = int(time())
                expires = starts + MAX_LEASE_SECONDS
                budget = budget_for(starts, expires, rate, tariff)
                check_headroom(db, plan_result["migration_reserved_nano_usd"])
                db.execute(
                    "INSERT INTO eka_vertex_migration_scope VALUES (?,?,?,?)",
                    (REFERENCE, identity, starts, expires),
                )
                db.execute(
                    "INSERT INTO development_spend_approval VALUES (?,?)",
                    (REFERENCE, budget.binding),
                )
            else:
                previous, starts, expires = prior
                if previous != identity:
                    raise ValueError(
                        "The existing migration lease is bound to different inputs or terms"
                    )
                budget = budget_for(starts, expires, rate, tariff)
                budget.confirm(db)
            if time() >= budget.expires_at:
                raise CampaignFailure("forbidden")
            return budget


def read_results(db):
    return {
        (name, chunk_id): (request_sha256, version, vector)
        for name, chunk_id, request_sha256, version, vector in db.execute(
            """SELECT profile, chunk_id, request_sha256, model_version, vector
               FROM eka_vertex_migration_result WHERE reference=?""",
            (REFERENCE,),
        )
    }


def migrate_one(usage, budget, binding, item, expected_version):
    deadline = min(monotonic() + REQUEST_SECONDS, monotonic() + budget.expires_at - time())

    def guard():
        if time() >= budget.expires_at or monotonic() >= deadline:
            raise CampaignFailure("timeout")
        credential_handle(binding)

    def record(db, attempt, _day):
        used, held, incomplete = db.execute(
            """SELECT count(*), coalesce(sum(s.accounted),0), coalesce(sum(m.vector IS NULL),0)
               FROM eka_vertex_migration_result m JOIN development_spend s USING(attempt_id)
               WHERE m.reference=?""",
            (REFERENCE,),
        ).fetchone()
        hold = item.reserve * budget.embedding_input_rate
        # The new reservation is already visible in this transaction.
        check_headroom(db, 0)
        if used >= MAX_ATTEMPTS or held + hold > MIGRATION_CAP or incomplete:
            raise CampaignFailure("spend_limit")
        db.execute(
            """INSERT INTO eka_vertex_migration_result
               (reference,profile,chunk_id,request_sha256,attempt_id) VALUES (?,?,?,?,?)""",
            (REFERENCE, item.profile, item.chunk_id, item.fingerprint, attempt),
        )

    handle = credential_handle(binding)
    config = (
        f"url = {_curl_value(ENDPOINT)}\n"
        'header = "Content-Type: application/json"\n'
        f'header = "Authorization: Bearer {handle}"\n'
        f"data-binary = {_curl_value(item.encoded)}\n"
    ).encode("ascii")
    with usage.exclusive():
        attempt = usage.reserve(
            MODEL,
            "embedContent",
            deadline,
            guard,
            input_tokens=item.reserve,
            require_paid=True,
            authorized_end=budget.expires_at,
            record_attempt=record,
            budget=budget,
        )
        started = monotonic()
        status = reported = None
        try:

            def dispatch(start):
                guard()
                process = start()
                try:
                    with closing(usage.connect()) as db, db:
                        marked = db.execute(
                            """UPDATE eka_vertex_migration_result SET started=1
                               WHERE attempt_id=? AND started=0""",
                            (attempt,),
                        ).rowcount
                        if marked != 1:
                            raise CampaignFailure("forbidden")
                except BaseException:
                    process.cancel()
                    raise
                return process

            status, body = _start_bounded_request(
                ["--proxy", _sandbox_proxy(), "--noproxy", ""],
                config,
                deadline,
                dispatch,
            ).finish()
            if status != 200:
                raise CampaignFailure("quota" if status == 429 else "provider_rejected")
            data = strict_json(body)
            parsed, count = prediction(data)
            reported = (count, 0)
            version = data.get("modelVersionId")
            if (
                parsed["statistics"].get("truncated") is not False
                or data.get("model", MODEL_PATH) != MODEL_PATH
                or (
                    version is not None
                    and (type(version) is not str or not 1 <= len(version) <= 128)
                )
                or (expected_version is not ... and version != expected_version)
                or count > item.reserve
                or monotonic() >= deadline
            ):
                raise CampaignFailure("protocol")
            vector = canonical_json(normalize(parsed["values"], DIMENSION))
        except BaseException:
            usage.finish(
                attempt, started, status, "migration_stopped", {}, (None, None), None, reported
            )
            raise
        # Settle usage and commit the resumable vector together. A crash before
        # commit retains a hold and makes the job stop rather than send twice.
        with closing(usage.connect()) as db, db:
            db.execute(
                """UPDATE development_attempt SET http_status=200, outcome='ok',
                   elapsed_ms=?, input_tokens=?, output_tokens=0 WHERE id=?""",
                (round((monotonic() - started) * 1000), count, attempt),
            )
            spend.settle(db, attempt, reported)
            completed = db.execute(
                """UPDATE eka_vertex_migration_result SET model_version=?, vector=?
                   WHERE attempt_id=? AND started=1 AND vector IS NULL""",
                (version, vector, attempt),
            ).rowcount
            if completed != 1:
                raise CampaignFailure("forbidden")
        return version


def publish(indexes, output, inputs, rows):
    if output.exists():
        raise ValueError("The Vertex release path must be fresh")
    expected = {(item.profile, item.chunk_id): item.fingerprint for item in inputs}
    if set(expected) != set(rows) or any(
        stamp != expected[key] or vector is None for key, (stamp, _, vector) in rows.items()
    ):
        raise ValueError("A complete Vertex release needs every reviewed vector")
    versions = {version for _, version, _ in rows.values()}
    if len(versions) != 1:
        raise ValueError("The Vertex publisher model version changed")
    manifest = {
        "authority": REFERENCE,
        "project": PROJECT,
        "location": LOCATION,
        "model": MODEL,
        "task_type": "RETRIEVAL_DOCUMENT",
        "dimension": DIMENSION,
        "model_version_id": next(iter(versions)),
        "embedding_profile": PROFILE.version,
        "profile_lock_sha256": LOCK_SHA256,
        "source_index_sha256": HOSTED_SHA256,
        "index_sha256": {},
        "counts": {},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".vertex-", dir=output.parent) as temporary:
        stage = Path(temporary) / "release"
        stage.mkdir(mode=0o700)
        for name, expected_hash in HOSTED_SHA256.items():
            target = stage / name / "index.db"
            target.parent.mkdir(mode=0o700)
            original = indexes / name / "index.db"
            if hash_file(original) != expected_hash:
                raise ValueError("Source index changed before Vertex publication")
            uri = original.as_uri() + "?mode=ro&immutable=1"
            vectors = sorted((key[1], row[2]) for key, row in rows.items() if key[0] == name)
            for _, raw in vectors:
                normalize(strict_json(raw), DIMENSION)
            with (
                closing(sqlite3.connect(uri, uri=True)) as source,
                closing(sqlite3.connect(target)) as dest,
            ):
                source.backup(dest)
                with dest:
                    dest.execute("DELETE FROM vectors")
                    dest.executemany("INSERT INTO vectors VALUES (?,?)", vectors)
                    dest.execute(
                        "UPDATE vector_index SET profile=?", (canonical_json(asdict(PROFILE)),)
                    )
                if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError("Migrated index failed integrity verification")
            with VectorStore(target, read_only=True) as store:
                if len(store.index_document_inputs()) != len(vectors):
                    raise ValueError("Published vector count does not match the frozen corpus")
                store.current_build(SimpleNamespace(profile=PROFILE))
            manifest["counts"][name] = len(vectors)
            manifest["index_sha256"][name] = hash_file(target)
        notice_path = stage / "data-notices.txt"
        notice_path.write_text(SOURCE_NOTICES, encoding="utf-8")
        manifest["data_notices_sha256"] = hash_file(notice_path)
        (stage / "vertex-provenance.json").write_text(frame_json(manifest) + "\n", encoding="utf-8")
        stage.rename(output)


def run(args, inputs, plan_result):
    _sandbox_only()
    if os.environ.get("SANDBOX_NAME") != "eka-dev":
        raise ValueError("Use the authorized eka-dev sandbox")
    handle = os.getenv("EKA_VERTEX_ACCESS_TOKEN", "")
    binding = SimpleNamespace(credential_binding=digest(handle))
    credential_handle(binding)
    _sandbox_proxy()
    check_curl()
    if not args.tariff_reference:
        raise ValueError("Paid execution requires the verified Vertex tariff reference")
    if args.output is None or args.output.exists():
        raise ValueError("Paid execution requires a fresh Vertex output path")
    usage = MigrationUsage(
        Path.home() / ".local/share/eka/eka23-development", require_existing=True
    )
    identity = digest(
        [
            REFERENCE,
            PROJECT,
            ENDPOINT,
            binding.credential_binding,
            args.rate_nano_usd,
            args.tariff_reference,
            str(args.output),
            [i.fingerprint for i in inputs],
        ]
    )
    budget = prepare_lease(usage, identity, plan_result, args.rate_nano_usd, args.tariff_reference)
    with closing(usage.connect()) as db:
        rows = read_results(db)
        expected = {(item.profile, item.chunk_id): item.fingerprint for item in inputs}
        if any(expected.get(key) != row[0] or row[2] is None for key, row in rows.items()):
            raise ValueError(
                "An attempted chunk lacks a completed vector. Its hold is preserved; no resend"
            )
        check_headroom(
            db,
            sum(
                i.reserve * args.rate_nano_usd
                for i in inputs
                if (i.profile, i.chunk_id) not in rows
            ),
        )
    versions = {version for _, version, _ in rows.values()}
    if len(versions) > 1:
        raise ValueError("Stored Vertex model versions disagree")
    version = next(iter(versions), ...)
    completed = len(rows)
    print(frame_json({"completed": completed, "total": len(inputs)}), flush=True)
    for item in inputs:
        if (item.profile, item.chunk_id) in rows:
            continue
        version = migrate_one(usage, budget, binding, item, version)
        completed += 1
        if completed % 100 == 0 or completed == len(inputs):
            print(frame_json({"completed": completed, "total": len(inputs)}), flush=True)
        sleep(PACE_SECONDS)
    with usage.exclusive(), closing(usage.connect()) as db:
        publish(args.indexes, args.output, inputs, read_results(db))
    print(
        frame_json(
            {
                "vertex_release": str(args.output),
                "provenance_sha256": hash_file(args.output / "vertex-provenance.json"),
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("indexes", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rate-nano-usd", type=int)
    parser.add_argument("--tariff-reference")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    args.release = args.release.resolve()
    args.indexes = args.indexes.resolve()
    if args.output is not None:
        args.output = args.output.resolve()
    if args.execute and (
        not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", os.getenv("EKA_VERTEX_ACCESS_TOKEN", ""))
    ):
        parser.error("the authorized renewable Vertex placeholder is absent")
    if args.execute and args.rate_nano_usd is None:
        parser.error("paid execution requires an explicitly verified tariff rate")
    if args.rate_nano_usd is None:
        args.rate_nano_usd = 300
    inputs = frozen_inputs(args.release, args.indexes)
    result = plan(inputs, args.rate_nano_usd)
    print(frame_json(result), flush=True)
    if not 300 <= args.rate_nano_usd <= result["max_rate_within_migration_cap"]:
        parser.error(
            "the tariff and conservative input reserve must fit the approved migration cap"
        )
    if args.execute:

        def stop(_signum, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, stop)
        try:
            run(args, inputs, result)
        except KeyboardInterrupt:
            parser.exit(
                130, "Vertex migration stopped; committed attempts and vectors are retained\n"
            )
        except CampaignFailure as exc:
            parser.exit(1, f"Vertex migration stopped ({exc.reason}); no request was retried\n")


if __name__ == "__main__":
    main()
