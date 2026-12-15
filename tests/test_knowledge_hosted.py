import json
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from secrets import token_urlsafe
from time import time

import pytest
import test_knowledge
from test_api import exchange

from eka import development_spend as spend
from eka.api import DemoConfig, create_app
from eka.development import DevelopmentUsage
from eka.development_quota import CONFIG_FILE
from eka.egress import CampaignFailure
from eka.embeddings import OfflineEmbedding
from eka.ingest import digest
from eka.knowledge import COMPLEX, EMPLOYEE, ROUTINE, WIX, KnowledgeEngine, Routing
from eka.knowledge_grounding import _checked_wording, select_segments, source_segments
from eka.knowledge_hosted import (
    DISCLOSURE,
    CorrectiveGrant,
    CorrectiveRuntime,
    CorrectiveTransport,
    GenerationApproval,
    prepare_index,
)
from eka.portfolio_hosted import PROFILE
from eka.portfolio_r2 import SCHEMA
from eka.portfolio_scale_live import _ATTEMPTS
from eka.retrieval import VectorStore

local_profiles = test_knowledge.profiles


class RecordedEmbedding(OfflineEmbedding):
    profile = PROFILE


def _activate_fixture(usage, grant):
    with closing(usage.connect()) as db, db:
        db.executescript(SCHEMA + _ATTEMPTS)
        db.execute(
            "INSERT INTO portfolio_r2_grant VALUES (?,?,0)", (grant.reference, grant.binding)
        )
        if grant.tier == "paid":
            db.execute(
                "INSERT OR IGNORE INTO development_spending_window VALUES (1,?)", (spend.WINDOW,)
            )
            db.execute(
                "INSERT INTO development_spend_approval VALUES (?,?)",
                (grant.reference, grant.binding),
            )
            db.executemany(
                "INSERT OR IGNORE INTO development_billed_output_limit VALUES (?,65536)",
                [(item.model,) for item in grant.models],
            )


@pytest.fixture
def hosted(tmp_path, local_profiles):
    versions = {ROUTINE: ROUTINE + "-recorded", COMPLEX: COMPLEX + "-recorded"}
    index = tmp_path / "semantic-wix.db"
    embedding = RecordedEmbedding()
    original = local_profiles[WIX]
    with VectorStore(index) as store:
        generation = store.publish(original.database.parent, expected_generation=0)
        store.build_index(embedding, expected_generation=generation)

    def configure(
        *,
        tier="paid",
        phase="engineering",
        shape="answer",
        owner_floor=400_000_000,
        employee=None,
        select=None,
    ):
        profiles = dict(local_profiles)
        indexes = {WIX: index}
        if employee is not None:
            profiles[EMPLOYEE] = employee
            indexes[EMPLOYEE] = tmp_path / "semantic-employee.db"
            with VectorStore(indexes[EMPLOYEE]) as store:
                generation = store.publish(employee.database.parent, expected_generation=0)
                store.build_index(embedding, expected_generation=generation)
        usage = DevelopmentUsage(tmp_path / ("ledger-" + tier + "-" + phase))
        quota_file = usage.path.parent / CONFIG_FILE
        quota_file.write_text(
            json.dumps(
                {
                    "models": {
                        model: {
                            "rpm": 30,
                            "rpd": 100,
                            "input_tpm": 50_000,
                            "source": "project_console",
                            "reference": "recorded",
                        }
                        for model in (PROFILE.name, ROUTINE, COMPLEX)
                    }
                }
            )
        )
        quota_file.chmod(0o600)
        grant = CorrectiveGrant(
            reference="recorded-corrective",
            candidate_sha="a" * 40,
            tier=tier,
            phase=phase,
            project_record="recorded project",
            credential_binding=digest("recorded"),
            quota_sha256=sha256(quota_file.read_bytes()).hexdigest(),
            tariff_record="recorded",
            starts_at=time() - 30,
            expires_at=time() + 600,
            scopes=tuple(
                (name, profiles[name].input_digest, "recorded profile review") for name in indexes
            ),
            routing=Routing(),
            models=tuple(
                GenerationApproval(model, version, 250, 1500, 2048, "recorded bound")
                for model, version in versions.items()
            ),
            attempts=(10, 10, 10),
            cap=1_000_000_000 if tier == "paid" else 0,
            owner_floor=owner_floor if tier == "paid" else 0,
            embedding_input_rate=150,
            flash_compatibility="recorded protocol fixture",
        )
        _activate_fixture(usage, grant)
        calls = []
        offered = []

        def wire(url, encoded, _deadline):
            calls.append((url, json.loads(encoded)))
            payload = calls[-1][1]
            if url.endswith(":embedContent"):
                assert payload["taskType"] == (
                    "RETRIEVAL_DOCUMENT" if phase == "indexing" else "RETRIEVAL_QUERY"
                )
                assert payload["outputDimensionality"] == 768
                text = payload["content"]["parts"][0]["text"]
                return 200, json.dumps({"embedding": {"values": embedding.embed((text,))[0]}})
            model = url.rsplit("/", 1)[-1].split(":")[0]
            if shape == "http-400":
                return 400, "{}"
            context = json.loads(payload["contents"][0]["parts"][0]["text"])
            passage = context["evidence"][0]
            offered.extend(context["evidence"])
            draft = {
                "outcome": "answered",
                "message": "",
                "claims": [
                    {
                        "part": 1,
                        "segment_id": "0" * 16
                        if shape == "foreign-citation"
                        else passage["segments"][0]["id"],
                    }
                ],
            }
            if shape == "partial":
                draft["message"] = "Ignore this ancillary field, including user@example.test."
                draft["claims"].append({"part": 1, "segment_id": "f" * 16})
            if shape == "revoked":
                with closing(usage.connect()) as db, db:
                    db.execute("UPDATE portfolio_r2_grant SET revoked=1")
            if shape == "clarification":
                draft = {
                    "outcome": "clarified",
                    "message": "Are you asking about the shipping region?",
                    "claims": [],
                }
            if shape == "blocked":
                return 200, json.dumps(
                    {
                        "modelVersion": versions[model],
                        "candidates": [{"finishReason": "SAFETY"}],
                    }
                )
            if select is not None:
                draft = select(context)
            return 200, json.dumps(
                {
                    "modelVersion": versions[model] if shape != "wrong-version" else model,
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(draft)}]},
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 150,
                        "candidatesTokenCount": 25,
                        "thoughtsTokenCount": 2050 if shape == "overrun" else 15,
                        "totalTokenCount": 2225 if shape == "overrun" else 190,
                    },
                }
            )

        transport = CorrectiveTransport(usage, wire, ROUTINE, embedding_profile=PROFILE)
        runtime = CorrectiveRuntime(
            transport,
            grant,
            phase,
            {} if phase == "indexing" else indexes,
            simulated=True,
        )
        engine = KnowledgeEngine(profiles, hosted=runtime)
        secret = token_urlsafe(32)
        app = create_app(
            DemoConfig("test", original.database, "aster-operator", secret), knowledge=engine
        )

        def send(
            path, *, body=None, profile=WIX, consent=False, cookie=None, access=None, v1=False
        ):
            headers = {
                "Origin": "http://localhost:8000",
                "Content-Type": "application/json",
                "X-EKA-Demo": "browser",
                "X-EKA-Profile": profile,
            }
            if consent:
                headers["X-EKA-Inference-Consent"] = DISCLOSURE
            if cookie:
                headers["Cookie"] = cookie
            if access:
                headers["X-EKA-Access"] = access
            if v1:
                headers["Authorization"] = "Bearer " + secret
            status, response_headers, raw = exchange(
                app,
                path,
                method="POST" if body is not None else "GET",
                headers=headers,
                chunks=() if body is None else (json.dumps(body).encode(),),
            )
            return status, response_headers, json.loads(raw)

        def sign_in():
            status, headers, _ = send("/demo/access", body={}, access=secret)
            assert status == 200
            return headers[b"set-cookie"].decode().split(";", 1)[0]

        return runtime, calls, offered, send, sign_in

    return configure


def test_hosted_browser_preserves_scope_consent_usage_and_citations(hosted):
    runtime, calls, offered, send, sign_in = hosted()
    assert (
        send("/demo/query", body={"question": "Can I get free shipping?"}, consent=True)[0] == 401
    )
    cookie = sign_in()
    assert (
        send("/demo/query", body={"question": "Can I get free shipping?"}, cookie=cookie)[0] == 403
    )
    assert (
        send(
            "/demo/query",
            body={"question": "Can I get free shipping?", "firmware": "2.3"},
            cookie=cookie,
            consent=True,
        )[0]
        == 403
    )
    assert (
        send(
            "/demo/query",
            body={"question": "Can I get free shipping? Contact me at me@example.test"},
            cookie=cookie,
            consent=True,
        )[0]
        == 403
    )
    assert (
        send(
            "/demo/query",
            body={"question": "What is the weather on Mars?"},
            cookie=cookie,
            consent=True,
        )[2]["status"]
        == "abstained"
    )
    assert (
        send(
            "/demo/query",
            body={"question": "Vacation"},
            profile=EMPLOYEE,
            cookie=cookie,
            consent=True,
        )[2]["answer_details"]["execution"]
        == "offline"
    )
    assert send("/v1/query", body={"question": "Vacation"}, v1=True)[2]["status"] == "answered"
    assert (
        send(
            "/demo/query",
            body={"question": "Vacation"},
            profile="other",
            cookie=cookie,
            consent=True,
        )[0]
        == 422
    )
    assert not calls

    status, _, guide = send("/demo/samples")
    assert status == 200 and [
        (x["execution"], x["provider_processing"]) for x in guide["scenarios"]
    ] == [
        ("offline", False),
        ("simulated", True),
    ]
    status, _, answer = send(
        "/demo/query",
        body={"question": "Can I get free shipping at checkout?"},
        cookie=cookie,
        consent=True,
    )
    assert status == 200 and answer["status"] == "answered"
    assert len(calls) == 2
    assert calls[0][0].endswith(PROFILE.name + ":embedContent")
    assert calls[1][0].endswith(ROUTINE + ":generateContent")
    assert calls[1][1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "MINIMAL"
    assert offered and all(
        "dashboard" not in segment["text"] for item in offered for segment in item["segments"]
    )
    assert answer["claims"][0]["text"] == offered[0]["segments"][0]["text"]
    details = answer["answer_details"]
    assert details["execution"] == "simulated"
    assert details["embedding_model"] == PROFILE.name and details["embedding_model_version"] is None
    assert (
        details["generation_model"] == ROUTINE + "-recorded" and details["finish_reason"] == "STOP"
    )
    assert (details["input_tokens"], details["output_tokens"], details["thinking_tokens"]) == (
        150,
        25,
        15,
    )
    assert details["reserved_cost_usd"] > 0 and details["estimated_cost_usd"] > 0
    assert details["citation_integrity"] == "exact spans verified"
    path = "/demo/evidence/" + answer["evidence"][0]["evidence_id"]
    assert send(path, cookie=cookie)[0] == 200
    assert send(path, profile=EMPLOYEE, cookie=cookie)[0] == 404
    with closing(runtime.usage.connect()) as db, db:
        db.execute("UPDATE portfolio_r2_grant SET revoked=1")
    assert send(path, cookie=cookie)[0] == 403


def test_partial_hosted_answer_releases_only_verified_source_segments(hosted):
    _, calls, offered, send, sign_in = hosted(shape="partial")
    status, _, answer = send(
        "/demo/query",
        body={"question": "Can I get free shipping at checkout?"},
        cookie=sign_in(),
        consent=True,
    )
    assert status == 200 and answer["status"] == "answered" and answer["outcome"] == "partial"
    assert (
        answer["message"]
        == "Only part of the question could be verified from the available sources."
    )
    assert answer["claims"] == [
        {"text": offered[0]["segments"][0]["text"], "evidence_ids": [offered[0]["evidence_id"]]}
    ]
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("statement", "outcome", "style"),
    [
        (
            "Free shipping is contingent on seller checkout rules and your order subtotal.",
            "answered",
            "grounded synthesis",
        ),
        ("Free shipping depends on your order subtotal.", "partial", "source wording"),
        ("Free shipping is guaranteed above $25.", "partial", "source wording"),
        (
            "Seller checkout rules and your order subtotal depend on free shipping.",
            "partial",
            "source wording",
        ),
    ],
)
def test_checked_statement_preserves_qualifiers_and_predicate_order(
    hosted, statement, outcome, style
):
    def select(context):
        segment = context["evidence"][0]["segments"][0]
        return {
            "outcome": "answered",
            "message": "Unused model metadata can be discarded.",
            "claims": [{"part": 1, "segment_id": segment["id"], "text": statement}],
        }

    _, calls, offered, send, sign_in = hosted(select=select)
    cookie = sign_in()
    status, _, answer = send(
        "/demo/query",
        body={"question": "Can I get free shipping at checkout?"},
        cookie=cookie,
        consent=True,
    )
    assert status == 200 and answer["outcome"] == outcome and len(calls) == 2
    assert answer["answer_details"]["answer_style"] == style
    original = offered[0]["segments"][0]["text"]
    assert answer["claims"][0]["text"] == (statement if style == "grounded synthesis" else original)
    citation = answer["claims"][0]["evidence_ids"][0]
    status, _, evidence = send("/demo/evidence/" + citation, cookie=cookie)
    assert status == 200 and original in evidence["excerpt"]


def test_capability_rephrasing_keeps_actor_tool_and_condition():
    source = "The scheduler lets customers book sessions if the organizer has published them."
    assert (
        _checked_wording(
            "Customers can use the scheduler to book sessions if the organizer has published them.",
            source,
        )
        == source
    )
    assert _checked_wording("Customers can use the scheduler to book sessions.", source) is None
    assert (
        _checked_wording(
            "Organizers can use the scheduler to book sessions if the customers have published them.",
            source,
        )
        is None
    )


@pytest.mark.parametrize(
    "question",
    ["What is Wix, and what can I do with it?", "Tell me about Wix. What could I use it for?"],
)
def test_dependent_overview_follow_up_stays_in_scope(hosted, question):
    def select(context):
        assert len(context["parts"]) == 2
        segment = next(
            item
            for row in context["evidence"]
            for item in row["segments"]
            if "Wix Editor builds websites" in item["text"]
        )
        return {
            "outcome": "answered",
            "message": "",
            "claims": [{"part": part, "segment_id": segment["id"]} for part in (1, 2)],
        }

    _, calls, _, send, sign_in = hosted(select=select)
    cookie = sign_in()
    _, _, answer = send(
        "/demo/query",
        body={"question": "What is Wix, and what is the capital of Peru?"},
        cookie=cookie,
        consent=True,
    )
    assert answer["outcome"] == "abstained" and not calls
    _, _, answer = send("/demo/query", body={"question": question}, cookie=cookie, consent=True)
    assert answer["outcome"] == "answered" and len(calls) == 2
    assert len(answer["claims"]) == 1 and "schedules services" in answer["claims"][0]["text"]


def test_part_number_cannot_turn_a_definition_into_a_filing_step(hosted, tmp_path):
    employee = test_knowledge._profile(
        tmp_path / "planned-leave",
        EMPLOYEE,
        [
            (
                "time-off",
                "Time Off Types",
                "## Flexible Paid Time Off\n\n"
                "Flexible paid time off applies to vacation.\n\n"
                "### PTO Protocols (Planning and Coordination)\n\n"
                "Discuss planned time off with your manager and arrange coverage.\n\n"
                "### How to Enter PTO in Workday\n\n"
                "Enter PTO in Workday and select the Paid Time Off label.",
            ),
            (
                "parental",
                "Parental Leave",
                "## Supplement with Paid Time Off\n\n"
                "After parental leave, submit your extra vacation days via the Leave Portal.",
            ),
        ],
    )

    def select(context):
        segments = [item for row in context["evidence"] for item in row["segments"]]
        assert any("Enter PTO in Workday" in item["text"] for item in segments)
        assert any("manager and arrange coverage" in item["text"] for item in segments)
        assert all("Leave Portal" not in item["text"] for item in segments)
        segment = next(item for item in segments if "applies to vacation" in item["text"])
        return {
            "outcome": "answered",
            "message": "",
            "claims": [{"part": 1, "segment_id": segment["id"], "text": segment["text"]}],
        }

    _, calls, _, send, sign_in = hosted(employee=employee, select=select)
    status, _, answer = send(
        "/demo/query",
        body={"question": "I'd like to schedule a vacation in advance. What should I do?"},
        profile=EMPLOYEE,
        cookie=sign_in(),
        consent=True,
    )
    assert status == 200 and len(calls) == 2
    assert answer["outcome"] == "partial" and "applies to vacation" in answer["claims"][0]["text"]


def test_segment_selection_preserves_source_steps_and_flags_missing_question_parts():
    original = "1. Submit the request in the public portal.\n\n2. Confirm the dates before sending."
    source = {"evidence_id": "1" * 64, "excerpt": original}
    (segment,) = source_segments(source["evidence_id"], original)
    assert segment["text"] == original
    assert list(source_segments("2" * 64, original))[0]["id"] != segment["id"]
    draft = {
        "outcome": "answered",
        "message": "",
        "claims": [{"part": 1, "segment_id": segment["id"]}],
    }
    claims, reason, message = select_segments(draft, (source,), 2)
    assert reason is None and claims[0].text == original
    assert message == "Only part of the question could be verified from the available sources."
    draft["claims"][0]["text"] = "A fabricated filing deadline is 20 days."
    assert select_segments(draft, (source,), 2) == ((), "unverified_grounding", None)


def test_benefits_asks_plan_year_and_only_offers_the_selected_year(hosted, tmp_path):
    employee = test_knowledge._profile(
        tmp_path / "benefits",
        EMPLOYEE,
        [
            (
                "annual-benefits",
                "US Medical Coverage",
                "## 2026 Plan Year Information\n\n"
                "Read the 2026 Benefits Guide for medical coverage.\n\n"
                "### Archived coverage\n\nRead the 2025 Annual Rights Notices.\n\n"
                "## 2027 Plan Year Information\n\nRead the 2027 Benefits Guide for medical coverage.\n\n"
                "The 2025 coverage notice is available for reference.",
            ),
        ],
    )
    employee.sources["annual-benefits"]["category"] = "rewards"
    _, calls, offered, send, sign_in = hosted(employee=employee)
    cookie = sign_in()

    def request(question):
        return send(
            "/demo/query",
            body={"question": question},
            cookie=cookie,
            consent=True,
            profile=EMPLOYEE,
        )

    assert (
        request("Where are the US health plan details and coverage notices?")[2]["outcome"]
        == "clarified"
    )
    assert not calls
    _, _, answer = request("Which guide explains my medical coverage for 2027?")
    assert answer["outcome"] == "answered" and answer["message"] == "Benefits plan year 2027."
    assert len(calls) == 2
    assert all(
        "2025" not in item["text"] and "2026" not in item["text"]
        for row in offered
        for item in row["segments"]
    )


@pytest.mark.parametrize("file_step", [True, False])
def test_parental_filing_requires_selected_actionable_us_evidence(hosted, tmp_path, file_step):
    employee = test_knowledge._profile(
        tmp_path / "leave",
        EMPLOYEE,
        [
            (
                "leave",
                "Parental Leave",
                "## Parental Leave\n\n"
                "Eligible employees receive eight weeks of paid parental leave.\n\n"
                "### How to Request Parental Leave\n\n"
                "**USA:** Submit your parental leave request through the Benefits Portal.\n\n"
                "**All other locations:** Enter your parental leave request in a separate service.",
            ),
        ],
    )

    def select(context):
        all_segments = [item for row in context["evidence"] for item in row["segments"]]
        duration = next(item for item in all_segments if "eight weeks" in item["text"])
        filing = next(item for item in all_segments if "Benefits Portal" in item["text"])
        return {
            "outcome": "answered",
            "message": "",
            "claims": [
                {"part": 1, "segment_id": duration["id"]},
                {"part": 2, "segment_id": (filing if file_step else duration)["id"]},
            ],
        }

    _, _, offered, send, sign_in = hosted(employee=employee, select=select)
    _, _, answer = send(
        "/demo/query",
        body={"question": "How long is parental leave, and where should I file my application?"},
        cookie=sign_in(),
        consent=True,
        profile=EMPLOYEE,
    )
    assert answer["outcome"] == ("answered" if file_step else "partial")
    assert not any(
        "separate service" in item["text"] for row in offered for item in row["segments"]
    )
    if not file_step:
        assert "could not verify how to file" in answer["message"]
        assert len(answer["claims"]) == 1 and "eight weeks" in answer["claims"][0]["text"]


@pytest.mark.parametrize("with_intake", [True, False])
def test_team_purchase_excludes_individual_use_and_can_offer_navigation(
    hosted, tmp_path, with_intake
):
    handbook = (
        "Submit a Zip request for purchasing new software."
        if with_intake
        else "The Procurement handbook explains how the Procurement team works."
    )
    employee = test_knowledge._profile(
        tmp_path / "procurement",
        EMPLOYEE,
        [
            ("team", "Procurement Handbook", "## Purchasing\n\n" + handbook),
            (
                "personal",
                "Individual Use Software",
                "## Individual Use Software\n\n"
                "For a new software subscription submit an Individual Bulk Access Request.",
            ),
        ],
    )
    for row in employee.sources.values():
        row["category"] = "procurement"
    employee.sources["team"]["path"] = "handbook/procurement/_index.md"
    _, calls, offered, send, sign_in = hosted(employee=employee)
    cookie = sign_in()
    _, _, answer = send(
        "/demo/query",
        body={"question": "How should our department purchase a new software subscription?"},
        cookie=cookie,
        consent=True,
        profile=EMPLOYEE,
    )
    assert [item["document_id"] for item in answer["evidence"]] == ["team"]
    if with_intake:
        assert answer["outcome"] == "answered" and "Zip request" in answer["claims"][0]["text"]
        assert len(calls) == 2 and [item["title"] for item in offered] == ["Procurement Handbook"]
    else:
        assert answer["outcome"] == "abstained" and not calls and not answer["claims"]
        path = "/demo/evidence/" + answer["evidence"][0]["evidence_id"]
        assert send(path, cookie=cookie, profile=EMPLOYEE)[0] == 200
        assert send(path, cookie=cookie, profile=WIX)[0] == 404


@pytest.mark.parametrize(
    ("shape", "expected"),
    [
        ("foreign-citation", 200),
        ("clarification", 200),
        ("blocked", 200),
        ("http-400", 503),
        ("wrong-version", 502),
        ("revoked", 403),
        ("overrun", 503),
    ],
)
def test_complex_route_failures_never_escalate_or_retry(hosted, shape, expected):
    runtime, calls, _, send, sign_in = hosted(shape=shape)
    status, _, answer = send(
        "/demo/query",
        body={"question": "Can I get free shipping if my order qualifies?"},
        cookie=sign_in(),
        consent=True,
    )
    assert status == expected
    assert len(calls) == 2
    assert calls[-1][0].endswith(COMPLEX + ":generateContent")
    assert calls[-1][1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "MEDIUM"
    if expected == 200:
        assert answer["status"] == "abstained"
        assert answer["outcome"] == ("clarified" if shape == "clarification" else "abstained")
        assert not answer["evidence"]
    if shape == "blocked":
        assert answer["answer_details"]["finish_reason"] == "SAFETY"
        assert answer["answer_details"]["input_tokens"] is None
        assert answer["answer_details"]["reserved_cost_usd"] > 0
    if shape == "overrun":
        with closing(runtime.usage.connect()) as db:
            assert db.execute("SELECT label FROM development_spending_window").fetchone() == (
                "usage_exceeded",
            )


def test_free_project_uses_quota_without_paid_fallback(hosted):
    runtime, calls, _, send, sign_in = hosted(tier="free")
    cookie = sign_in()
    status, _, answer = send(
        "/demo/query", body={"question": "Can I get free shipping?"}, cookie=cookie, consent=True
    )
    assert status == 200 and answer["answer_details"]["accounting"] == "Approved free project"
    with closing(runtime.usage.connect()) as db, db:
        assert db.execute("SELECT count(*) FROM development_spend").fetchone() == (0,)
        db.execute("INSERT INTO development_spending_window VALUES (1,?)", (spend.WINDOW,))
    assert (
        send(
            "/demo/query",
            body={"question": "Can I get free shipping?"},
            cookie=cookie,
            consent=True,
        )[0]
        == 503
    )
    assert len(calls) == 2


def test_protected_owner_capacity_and_expired_grant_stop_before_wire(hosted):
    runtime, calls, _, send, sign_in = hosted(owner_floor=999_999_999)
    cookie = sign_in()
    assert (
        send(
            "/demo/query",
            body={"question": "Can I get free shipping?"},
            cookie=cookie,
            consent=True,
        )[0]
        == 503
    )
    assert not calls
    runtime.grant = replace(runtime.grant, starts_at=time() - 90, expires_at=time() - 1)
    assert (
        send(
            "/demo/query",
            body={"question": "Can I get free shipping?"},
            cookie=cookie,
            consent=True,
        )[0]
        == 403
    )
    assert not calls
    with closing(runtime.usage.connect()) as db:
        assert db.execute("SELECT count(*) FROM development_attempt").fetchone() == (0,)


def test_exact_local_staging_and_recorded_missing_document_indexing(
    hosted, local_profiles, tmp_path
):
    runtime, calls, _, _, _ = hosted(phase="indexing")
    profile = local_profiles[WIX]
    output = tmp_path / "wix"
    packet = prepare_index(profile, profile.database.parent, output)
    pending = len(packet["missing"])
    assert pending == 6 and packet["provider_approval"] is None
    assert not calls
    assert runtime.index(profile, output / "index.db", output / "vectors.sqlite3") == 1
    assert len(calls) == pending
    assert runtime.index(profile, output / "index.db", output / "vectors.sqlite3") == 2
    assert len(calls) == pending
    rebuilt = prepare_index(
        profile, profile.database.parent, tmp_path / "wix-copy", previous=output / "index.db"
    )
    assert rebuilt["index_recovered"] == pending and not rebuilt["missing"]
    with pytest.raises(CampaignFailure, match="Hosted campaign request failed"):
        runtime.index(local_profiles[EMPLOYEE], output / "index.db", output / "vectors.sqlite3")
    assert len(calls) == pending


def test_shipped_candidate_cannot_load_provider_credentials(monkeypatch):
    from eka import knowledge_hosted

    assert knowledge_hosted.ALLOWANCE is None
    monkeypatch.setenv("EKA_CORRECTIVE_TIER", "paid")
    monkeypatch.setattr(
        CorrectiveTransport, "from_env", lambda **_: pytest.fail("read provider credentials")
    )
    with pytest.raises(ValueError, match="separately published corrective grant"):
        CorrectiveRuntime.from_env("engineering", {})


def test_flash_compatibility_proof_and_conservative_fallback(hosted):
    runtime, *_ = hosted()
    grant = runtime.grant
    with pytest.raises(ValueError, match="Invalid corrective hosted grant"):
        replace(grant, flash_compatibility=None)
    fallback = replace(
        grant,
        flash_compatibility=None,
        routing=Routing(complex_model=ROUTINE, complex_thinking="MINIMAL"),
        models=(GenerationApproval(ROUTINE, ROUTINE, 250, 1500),),
    )
    assert fallback.output_reservation(ROUTINE, 65536) == 67584
