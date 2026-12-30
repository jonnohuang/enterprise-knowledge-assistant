"""Focused offline fixture checks for the Vertex owner preparation tools."""

import io
import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace

import pytest

from scripts import complete_vertex_license as licensing
from scripts.prepare_vertex_owner_activation import PUBLIC_RATES, RATES, worst_case
from scripts.vertex_owner_relay import AUTHORITY, ORIGIN, RelayHandler
from src.eka.framework_profiles import HOSTED_SHA256, LOCK_SHA256
from src.eka.framework_vertex_index import LOCATION, PROFILE, PROJECT, REFERENCE


class MemoryRequest:
    def __init__(self, wire):
        self.input = io.BytesIO(wire)
        self.output = bytearray()

    def settimeout(self, _timeout):
        pass

    def makefile(self, *_args):
        return self.input

    def sendall(self, data):
        self.output.extend(data)


def relay(method, path, headers="", body=b"", *, product_recovery=False):
    request = MemoryRequest(f"{method} {path} HTTP/1.1\r\n{headers}\r\n".encode() + body)
    forwarded = []

    def exchange(wire, timeout):
        forwarded.append((wire, timeout))
        status = "404 Not Found" if path == "/demo/session" else "200 OK"
        return (
            f"HTTP/1.1 {status}\r\nContent-Length: 2\r\n"
            "Set-Cookie: eka_demo_session=fixture; HttpOnly\r\nCache-Control: no-store\r\n\r\n{}"
        ).encode()

    RelayHandler(
        request,
        ("127.0.0.1", 1),
        SimpleNamespace(exchange=exchange, product_recovery=product_recovery),
    )
    return bytes(request.output), forwarded


def test_private_browser_relay_preserves_bootstrap_and_authentication_headers():
    host = f"Host: {AUTHORITY}\r\n"
    browser = host + "X-EKA-Demo: browser\r\n"
    assert b"404 Not Found" in relay("GET", "/demo/session", browser)[0]
    assert b"200 OK" in relay("GET", "/demo/samples", host)[0]
    assert b"200 OK" in relay("GET", "/data-notices.txt", host)[0]
    assert b"200 OK" in relay("GET", "/demo/evidence/" + "a" * 64, browser)[0]

    post = browser + f"Origin: {ORIGIN}\r\nCookie: eka_demo_session=fixture\r\n"
    response, sends = relay(
        "POST", "/demo/consent?grant=false", post + "X-EKA-Processing-Scope: fixture\r\n"
    )
    assert b"Set-Cookie: eka_demo_session=fixture; HttpOnly" in response
    assert len(sends) == 1 and b"X-EKA-Processing-Scope: fixture\r\n" in sends[0][0]
    body = b'{"question":"synthetic"}'
    query = post + f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
    header = "X-EKA-Conversation: 11111111-1111-4111-a111-111111111111\r\n"
    response, sends = relay("POST", "/demo/query", query + header, body)
    assert b"200 OK" in response and len(sends) == 1 and sends[0][1] > 15
    assert sends[0][0].endswith(body)
    assert b"Cookie: eka_demo_session=fixture\r\n" in sends[0][0]
    assert header.encode() in sends[0][0]


def test_product_recovery_relay_keeps_a_bounded_query_timeout():
    body = b'{"question":"synthetic"}'
    headers = (
        f"Host: {AUTHORITY}\r\nOrigin: {ORIGIN}\r\nX-EKA-Demo: browser\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
    )
    assert relay("POST", "/demo/query", headers, body)[1][0][1] == 19
    assert relay("POST", "/demo/query", headers, body, product_recovery=True)[1][0][1] == 34
    assert relay("GET", "/readyz", f"Host: {AUTHORITY}\r\n", product_recovery=True)[1][0][1] == 8


def test_fenced_product_grant_counts_terminal_unknown_once(tmp_path, monkeypatch):
    from scripts import prepare_vertex_functional_continuation as continuation

    root = tmp_path / "session"
    root.mkdir(mode=0o700)
    admission = root / "admission.closed"
    admission.mkdir(mode=0o700)
    (admission / "worker.lock").touch(mode=0o600)
    sealed = root / "scope.json.closed"
    sealed.write_bytes(b"synthetic")
    sealed.chmod(0o600)
    expected = sha256(sealed.read_bytes()).hexdigest()
    reference = "customer-framework-vertex-engineering-8206578413-1"
    scope = SimpleNamespace(
        reference=reference,
        local_state=str(root / "admission"),
        starts_at=1,
        expires_at=2,
        product_recovery=True,
        retains_completed_unknown=False,
        max_queries=1,
        max_wire_starts=3,
        incremental_nano_usd=100,
    )
    monkeypatch.setattr(
        continuation, "VertexScope", SimpleNamespace(model_validate_json=lambda _: scope)
    )
    ledger = admission / "development-usage.sqlite3"
    with closing(sqlite3.connect(ledger)) as local:
        local.executescript("""
            CREATE TABLE framework_live_lease(scope_sha256, starts, expires);
            CREATE TABLE framework_query(status);
            CREATE TABLE framework_attempt(attempt, request_id, stage, digest, started);
            INSERT INTO framework_query VALUES (504);
            INSERT INTO framework_attempt VALUES(9, 'request', 'verification', 'wire', 1);
        """)
        local.execute("INSERT INTO framework_live_lease VALUES (?,1,2)", (expected,))
        local.commit()
    ledger.chmod(0o600)

    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE framework_paid_lease(reference, scope_sha256);
            CREATE TABLE framework_paid_grounded_link(attempt_id, local_attempt,
                request_id, stage, digest, launch_state, reference);
            CREATE TABLE development_attempt(id, elapsed_ms, outcome);
            CREATE TABLE development_spend(attempt_id, reported_input, reported_output,
                accounted, reserved, input_limit, output_limit);
            CREATE TABLE development_spend_rates(attempt_id, input_rate, output_rate);
            INSERT INTO development_attempt VALUES(1, 7000, 'interrupted');
            INSERT INTO development_spend VALUES(1, NULL, NULL, 60, 60, 10, 10);
            INSERT INTO development_spend_rates VALUES(1, 2, 4);
        """)
        db.execute("INSERT INTO framework_paid_lease VALUES (?,?)", (reference, expected))
        db.execute(
            "INSERT INTO framework_paid_grounded_link VALUES(1,9,'request','verification','wire','started',?)",
            (reference,),
        )
        assert continuation.closed_grant(db, root, reference, expected)[1:] == (1, 1, 60)

        (root / "worker").touch()
        with pytest.raises(ValueError, match="inactive fenced worker"):
            continuation.closed_grant(db, root, reference, expected)
        (root / "worker").unlink()

        db.execute("UPDATE development_attempt SET elapsed_ms=NULL")
        with pytest.raises(ValueError, match="unresolved"):
            continuation.closed_grant(db, root, reference, expected)
        db.execute("UPDATE development_attempt SET elapsed_ms=7000")
        db.execute("UPDATE development_spend SET reserved=50, accounted=50")
        with pytest.raises(ValueError, match="unresolved"):
            continuation.closed_grant(db, root, reference, expected)
        db.execute("UPDATE development_spend SET reserved=60, accounted=60")
        scope.incremental_nano_usd = 59
        with pytest.raises(ValueError, match="exceeds its own ceilings"):
            continuation.closed_grant(db, root, reference, expected)


@pytest.mark.parametrize(
    ("method", "path", "headers", "status"),
    (
        ("GET", "/", "Host: other.example\r\n", 403),
        ("GET", "/", f"Host: {AUTHORITY}\r\nHost: other.example\r\n", 403),
        ("GET", "/v1/query", f"Host: {AUTHORITY}\r\n", 403),
        ("POST", "/demo/query", f"Host: {AUTHORITY}\r\nOrigin: http://wrong\r\n", 403),
        (
            "POST",
            "/demo/query",
            f"Host: {AUTHORITY}\r\nOrigin: {ORIGIN}\r\nX-EKA-Demo: browser\r\nContent-Length: 16385\r\n",
            413,
        ),
        (
            "POST",
            "/demo/query",
            f"Host: {AUTHORITY}\r\nOrigin: {ORIGIN}\r\nX-EKA-Demo: browser\r\nTransfer-Encoding: chunked\r\n",
            400,
        ),
    ),
)
def test_relay_rejects_before_forwarding(method, path, headers, status):
    response, sends = relay(method, path, headers)
    assert response.startswith(f"HTTP/1.0 {status} ".encode())
    assert sends == []


def synthetic_release(root, modern):
    checksums = {}
    for profile, count in licensing.COUNTS.items():
        location = root / profile / "index.db"
        location.parent.mkdir(parents=True)
        with closing(sqlite3.connect(location)) as db, db:
            db.execute("CREATE TABLE vectors (id INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO vectors VALUES (?)", ((i,) for i in range(count)))
        checksums[profile] = licensing.hash_file(location)
    manifest = {
        "authority": REFERENCE,
        "project": PROJECT,
        "location": LOCATION,
        "model": PROFILE.name,
        "task_type": "RETRIEVAL_DOCUMENT",
        "dimension": PROFILE.dimension,
        "model_version_id": None,
        "embedding_profile": PROFILE.version,
        "profile_lock_sha256": LOCK_SHA256,
        "source_index_sha256": HOSTED_SHA256,
        "index_sha256": checksums,
        "counts": licensing.COUNTS,
    }
    if modern:
        (root / licensing.NOTICE).write_text(licensing.SOURCE_NOTICES, encoding="utf-8")
        manifest["data_notices_sha256"] = licensing.hash_file(root / licensing.NOTICE)
    return manifest


@pytest.mark.parametrize("modern", [False, True])
def test_license_completion_preserves_worker_bytes(tmp_path, monkeypatch, capsys, modern):
    from pathlib import Path

    source = tmp_path / "original"
    data = synthetic_release(source, modern)
    original = source / licensing.MANIFEST
    original.write_text(json.dumps(data), encoding="utf-8")
    raw = original.read_bytes()
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(sys, "argv", ["complete_vertex_license", str(source), digest])
    licensing.main()
    result = json.loads(capsys.readouterr().out)
    release = Path(result["activation_indexes"])
    assert original.read_bytes() == raw
    assert result["original_provenance_sha256"] == digest
    assert result["model_version_id"] is None
    assert result["activation_provenance_sha256"] == licensing.hash_file(
        release / licensing.MANIFEST
    )
    for profile in licensing.COUNTS:
        relative = f"{profile}/index.db"
        assert (source / relative).read_bytes() == (release / relative).read_bytes()
    if modern:
        assert source == release
        assert result["activation_provenance_sha256"] == digest
    else:
        assert source != release
        assert not (source / licensing.NOTICE).exists()
        assert (release / "vertex-provenance.original.json").read_bytes() == raw

    monkeypatch.setattr(sys, "argv", ["complete_vertex_license", str(source), "0" * 64])
    with pytest.raises(ValueError, match="differs from the migration worker"):
        licensing.main()


def test_owner_reservation_at_public_and_approved_rates():
    assert worst_case(PUBLIC_RATES, 65_536) == 466_668_800
    assert worst_case(RATES, 65_536) == 918_284_800


def test_register_only_completed_migration_and_preserve_historical_hold(tmp_path):
    from scripts.prepare_vertex_owner_activation import register
    from src.eka import development_spend as spend
    from src.eka.development import DevelopmentUsage
    from src.eka.framework_gemini import FrameworkGeminiBudget
    from src.eka.knowledge import ROUTINE
    from src.eka.vertex_index_migration import _SCHEMA

    paid = DevelopmentUsage(tmp_path / "paid")
    with closing(paid.connect()) as db, db:
        db.executescript(_SCHEMA)
        db.execute("INSERT INTO development_spending_window VALUES (1, ?)", (spend.WINDOW,))
        db.execute("INSERT INTO development_billed_output_limit VALUES (?, 65536)", (ROUTINE,))
        db.execute(
            "INSERT INTO development_attempt (id,day,started,model,method) VALUES (0,'fixture',0,?,'generateContent')",
            (ROUTINE,),
        )
        db.execute("INSERT INTO development_spend VALUES (0,1,1,400,400,NULL,NULL)")
        db.executemany(
            """INSERT INTO development_attempt (id,day,started,model,method,outcome)
               VALUES (?,'fixture',0,?,'embedContent','ok')""",
            ((i, PROFILE.name) for i in range(1, 4148)),
        )
        db.executemany(
            "INSERT INTO development_spend VALUES (?,1,0,300,300,1,0)",
            ((i,) for i in range(1, 4148)),
        )
        db.executemany(
            """INSERT INTO eka_vertex_migration_result (reference, profile, chunk_id, request_sha256,
                       attempt_id, started, vector) VALUES (?, 'fixture', ?, 'fixture', ?, 1, '[]')""",
            ((REFERENCE, str(i), i) for i in range(1, 4147)),
        )
    scope = SimpleNamespace(
        paid_state=str(paid.path.parent),
        budget_type=lambda: FrameworkGeminiBudget,
        owner_product=None,
        allow_repeats=False,
        local_state=str(tmp_path / "owner"),
        reference="customer-framework-vertex-owner-fixture",
        starts_at=int(spend.START) + 100,
        expires_at=int(spend.START) + 3700,
        billed_output_limit=65536,
        cumulative_nano_usd=10_000_000_000,
        incremental_nano_usd=1_000_000_000,
        tariff_record="fixture",
        structured_request_bytes=12_288,
        max_queries=4,
        max_attempts=8,
        approval="fixture",
        profiles=list(licensing.COUNTS),
    )
    with pytest.raises(ValueError, match="migration ledger is incomplete"):
        register(scope, "a" * 64)
    assert not (tmp_path / "owner").exists()
    with closing(paid.connect()) as db, db:
        db.execute(
            "INSERT INTO eka_vertex_migration_result VALUES (?, 'fixture', '4147', 'fixture', 4147, 1, NULL, '[]')",
            (REFERENCE,),
        )
    register(scope, "a" * 64)
    register(scope, "a" * 64)
    with closing(paid.connect()) as db:
        assert db.execute(
            "SELECT accounted, reported_input FROM development_spend WHERE attempt_id=0"
        ).fetchone() == (400, None)
        assert db.execute("SELECT count(*) FROM framework_paid_link").fetchone() == (0,)
        assert db.execute("SELECT scope_sha256 FROM framework_paid_lease").fetchone() == ("a" * 64,)


@pytest.mark.parametrize(
    ("migration", "engineering", "owner", "expected"),
    [
        (3_000_000_000, 10_000_000_000, 5_999_999_999, 1),
        (3_000_000_001, 0, 0, 0),
        (0, 10_000_000_001, 0, 0),
        (0, 0, 6_000_000_000, 0),
    ],
)
def test_owner_product_limits_include_prior_accounted_holds(
    migration, engineering, owner, expected
):
    from scripts.prepare_vertex_owner_activation import (
        ENGINEERING_OWNER,
        ORIGINAL_OWNER,
        OWNER_PRODUCT_LIMITS,
    )

    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(
            """CREATE TABLE development_spend (attempt_id, accounted, reported_input);
               CREATE TABLE eka_vertex_migration_result (attempt_id, reference);
               CREATE TABLE framework_paid_link (attempt_id, reference);"""
        )
        db.executemany(
            "INSERT INTO development_spend VALUES (?, ?, NULL)",
            [(1, migration), (2, engineering), (3, owner)],
        )
        db.execute("INSERT INTO eka_vertex_migration_result VALUES (1, ?)", (REFERENCE,))
        db.executemany(
            "INSERT INTO framework_paid_link VALUES (?, ?)",
            [(2, ENGINEERING_OWNER), (3, ORIGINAL_OWNER)],
        )
        assert OWNER_PRODUCT_LIMITS.remaining(db) == expected


def test_functional_qa_window_never_extends_engineering_authority():
    from scripts.prepare_vertex_owner_activation import (
        FUNCTIONAL_ENGINEERING_END,
        FUNCTIONAL_QA_SECONDS,
        functional_qa_duration,
    )

    assert functional_qa_duration(FUNCTIONAL_ENGINEERING_END - 2 * FUNCTIONAL_QA_SECONDS) == (
        FUNCTIONAL_QA_SECONDS
    )
    assert functional_qa_duration(FUNCTIONAL_ENGINEERING_END - 53) == 53
    with pytest.raises(ValueError, match="authorization has expired"):
        functional_qa_duration(FUNCTIONAL_ENGINEERING_END)


def test_functional_capacity_outlives_a_fenced_runtime():
    from scripts.prepare_vertex_functional_continuation import activation_window

    expired = (1_798_481_986, 1_798_496_386)
    now = expired[1] + 300
    renewed = (now, now + 14_400)

    with pytest.raises(ValueError, match="prior runtime history"):
        activation_window(9, None, now)
    with pytest.raises(ValueError, match="prior runtime history"):
        activation_window(9, expired, expired[0] - 1)
    with pytest.raises(ValueError, match="prior runtime history"):
        activation_window(8, expired, now)
    assert activation_window(9, expired, now) == renewed
    assert activation_window(10, renewed, renewed[1] + 1) == (
        renewed[1] + 1,
        renewed[1] + 14_401,
    )


def test_functional_continuation_reconciles_before_and_after_capacity_activation(
    monkeypatch, tmp_path
):
    from scripts import prepare_vertex_functional_continuation as continuation

    original = SimpleNamespace(cumulative_nano_usd=40_000_000_000, billed_output_limit=65_536)
    history = {
        continuation.FUNCTIONAL_QA_REFERENCE: (original, 7, 12, 15_684_300),
    }
    monkeypatch.setattr(
        continuation, "closed_grant", lambda _db, _root, reference, _sha: history[reference]
    )
    monkeypatch.setattr(continuation, "functional_qa_headroom", lambda _db: 15_000_000_000)

    windows = (
        (1_797_500_000, 1_797_514_400),
        (continuation.PRIOR_ENGINEERING_START, continuation.PRIOR_ENGINEERING_START + 14_400),
        (1_798_481_986, 1_798_496_386),
        (1_798_500_000, 1_798_514_400),
    )

    def add_slice(db, number, window, prior, used=(0, 0, 0)):
        reference = f"{continuation.FUNCTIONAL_QA_CONTINUATION}-{number}"
        scope = SimpleNamespace(starts_at=window[0], expires_at=window[1])
        history[reference] = (scope, *used)
        db.execute(
            "INSERT INTO framework_functional_continuation VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (number, reference, str(tmp_path), str(number), "source", "runtime", *window, *prior),
        )

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(continuation.TABLE)
        db.execute("CREATE TABLE development_spend (accounted)")
        before_slice_8 = (27, 58, 291_700_300)
        before_renewal = (37, 82, 321_594_150)
        before_first = (7, 12, 15_684_300)
        for number in (1, 2, 3, 4, 5, 6, 7):
            window = windows[0 if number < 3 else 1 if number < 7 else 2]
            prior = before_first if number == 1 else before_slice_8
            usage = (20, 46, 276_016_000) if number == 1 else (0, 0, 0)
            add_slice(db, number, window, prior, usage)
        add_slice(db, 8, windows[2], before_slice_8, (10, 24, 29_893_850))
        assert continuation.chain(db, tmp_path)[1:] == (9, windows[2], *before_renewal, 10)
        add_slice(db, 9, windows[3], before_renewal, (1, 3, 5_100_000))
        with pytest.raises(ValueError, match="authority is missing"):
            continuation.chain(db, tmp_path)
        db.execute(continuation.AUTHORITY_TABLE)
        db.execute(
            "INSERT INTO framework_functional_authority VALUES (1, ?, ?, 0)",
            (continuation.AUTHORITY_REVISION, str(tmp_path)),
        )
        next_totals = (38, 85, 326_694_150)
        assert continuation.chain(db, tmp_path)[1:] == (10, windows[3], *next_totals, 9)
        add_slice(db, 10, (windows[3][1], windows[3][1] + 14_400), next_totals)
        assert continuation.chain(db, tmp_path)[1:] == (
            11,
            (windows[3][1], windows[3][1] + 14_400),
            *next_totals,
            9,
        )
        db.execute("UPDATE framework_functional_authority SET revoked=1")
        with pytest.raises(ValueError, match="revoked"):
            continuation.chain(db, tmp_path)
        db.execute("DELETE FROM framework_functional_authority")
        db.execute("DELETE FROM framework_functional_continuation WHERE sequence >= 9")
        reference = f"{continuation.FUNCTIONAL_QA_CONTINUATION}-8"
        history[reference] = (history[reference][0], 9, 24, 29_893_850)
        with pytest.raises(ValueError, match="published capacity baseline"):
            continuation.chain(db, tmp_path)


def test_functional_revocation_requires_fencing_and_persists(tmp_path, monkeypatch):
    from pathlib import Path

    from scripts import prepare_vertex_functional_continuation as continuation

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    paid = tmp_path / ".local/share/eka/eka23-development"
    paid.mkdir(parents=True)
    ledger = paid / "development-usage.sqlite3"
    session = tmp_path / "engineering-session"
    grant = session / "grant-9"
    grant.mkdir(parents=True)
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("CREATE TABLE framework_functional_continuation(sequence INTEGER,session TEXT)")
        db.execute("INSERT INTO framework_functional_continuation VALUES (9, ?)", (str(session),))
        db.execute(continuation.AUTHORITY_TABLE)
        db.execute(
            "INSERT INTO framework_functional_authority VALUES (1, ?, ?, 0)",
            (continuation.AUTHORITY_REVISION, str(session)),
        )
    ledger.chmod(0o600)
    (grant / "scope.json").touch()
    with pytest.raises(ValueError, match="Stop and fence"):
        continuation.revoke(session)
    (grant / "scope.json").rename(grant / "scope.json.closed")
    (grant / "admission.closed").mkdir()
    continuation.revoke(session)
    with closing(sqlite3.connect(ledger)) as db:
        with pytest.raises(ValueError, match="revoked"):
            continuation.authority(db, session, required=True)
