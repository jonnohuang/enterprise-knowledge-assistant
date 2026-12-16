import json
from secrets import token_urlsafe

import pytest
from test_api import exchange

from eka.api import DemoConfig, create_app
from eka.embeddings import OfflineEmbedding
from eka.knowledge import (
    COMPLEX,
    EMPLOYEE,
    ROUTINE,
    WIX,
    KnowledgeEngine,
    Profile,
    Routing,
    index_input_digest,
    offline_draft,
)
from eka.knowledge_profiles import _safe_markdown
from eka.local_rag import LocalRAG
from eka.retrieval import VectorStore

DRAFT = "Submit the request in the time-off portal and confirm team coverage with your manager."
SYNTHESIS = "Arrange coverage with your manager and file the time-off request in the portal."


def _profile(root, profile, texts):
    root.mkdir()
    entries = []
    for name, title, value in texts:
        (root / f"{name}.md").write_text(value, encoding="utf-8")
        entries.append(
            {
                "tenant_id": "harbor-lab",
                "document_id": name,
                "title": title,
                "state": "active",
                "path": f"{name}.md",
                "source_label": "Synthetic fixture",
                "firmware": [],
                "visibility": {"scope": "tenant"},
            }
        )
    (root / "manifest.json").write_text(json.dumps({"revision": "test", "documents": entries}))
    database = root / "index.db"
    with VectorStore(database) as store:
        generation = store.publish(root, expected_generation=0)
        store.build_index(OfflineEmbedding(), expected_generation=generation)
        profile_digest = index_input_digest(store.index_document_inputs())
        _, rows = store.search_snapshot(
            "aster-operator", "procedure", OfflineEmbedding(), top_k=len(entries)
        )
    sources = {
        row["document_id"]: {
            "version": row["version_id"],
            "license": "Synthetic fixture",
            "path": row["document_id"] + ".md",
            "url": "https://example.test/policy/" + row["document_id"],
        }
        for row in rows
    }
    return Profile(profile, database, sources, profile_digest)


@pytest.fixture
def profiles(tmp_path):
    employee = _profile(
        tmp_path / EMPLOYEE,
        EMPLOYEE,
        [
            ("vacation", "Vacation and time off", "# Time off\n\n" + DRAFT),
            (
                "laptops",
                "Laptop repair",
                "# Laptop repair\n\nUse Equipment Desk to arrange repair of a damaged company laptop.",
            ),
        ],
    )
    wix = _profile(
        tmp_path / WIX,
        WIX,
        [
            (
                "shopper",
                "Free shipping eligibility",
                "# Shopper shipping\n\nFree shipping depends on seller checkout rules and your order subtotal.",
            ),
            (
                "merchant",
                "Setup free shipping",
                "# Merchant settings\n\nTo configure shipping in your store, use the dashboard and select a shipping region. "
                "Select Free Shipping\u00a0for orders over $50.\nDo not apply it to express delivery.",
            ),
            (
                "wix-bookings-overview",
                "Wix Bookings overview",
                "# Online scheduling\n\nCustomers can book private sessions and appointments online using Wix Bookings.",
            ),
            (
                "payment",
                "Connect a payment provider to your Wix site",
                "# Payment processing\n\nPick your payment provider through the site dashboard at any time.",
            ),
            (
                "wix-product-families",
                "Wix product families and features",
                "# Product families\n\nWix Editor builds websites, Wix Studio serves design teams, "
                "Wix Bookings schedules services, and Wix Payments processes payments.",
            ),
            (
                "wix-stores-overview",
                "Wix Stores overview",
                "# Digital sales\n\nUse Wix Stores to sell digital products for download.",
            ),
        ],
    )
    wix.sources["shopper"]["intent"] = "shopper"
    wix.sources["merchant"]["intent"] = "merchant"
    return {EMPLOYEE: employee, WIX: wix}


@pytest.fixture
def browser(profiles):
    config = DemoConfig(
        "test",
        profiles[EMPLOYEE].database,
        "aster-operator",
        token_urlsafe(32),
        browser_sessions=True,
    )

    def open_app(recording=None, *, selected_config=config, local_rag=None):
        app = create_app(
            selected_config,
            knowledge=KnowledgeEngine(profiles, recording=recording, local_rag=local_rag),
        )
        browser_headers = {"X-EKA-Demo": "browser", "Origin": "http://localhost:8000"}
        status, headers, _ = exchange(app, "/demo/session", method="POST", headers=browser_headers)
        assert status == 200
        browser_headers["Cookie"] = headers[b"set-cookie"].decode().split(";", 1)[0]

        def request(path, *, question=None, profile=EMPLOYEE, v1=False, authorized=True):
            headers = {"Authorization": "Bearer " + config.token} if v1 else dict(browser_headers)
            if not authorized:
                headers.pop("Cookie", None)
                headers.pop("Authorization", None)
            if profile is not None and not v1:
                headers["X-EKA-Profile"] = profile
            if question is not None:
                headers["Content-Type"] = "application/json"
            status, headers, raw = exchange(
                app,
                path,
                method="POST" if question is not None else "GET",
                headers=headers,
                chunks=[json.dumps({"question": question}).encode()]
                if question is not None
                else [],
            )
            assert headers[b"cache-control"] == b"no-store"
            return status, json.loads(raw)

        return request

    return open_app


def test_browser_profile_selection_and_v1_compatibility(browser):
    request = browser()
    _, samples = request("/demo/samples")
    assert [s["id"] for s in samples["scenarios"]] == [EMPLOYEE, WIX]
    assert request("/readyz") == (200, {"status": "ready"})
    status, employee = request("/demo/query", question="Vacation")
    assert status == 200 and employee["outcome"] == "answered"
    assert employee["answer_details"]["citation_integrity"] == "exact spans verified"
    assert employee["answer_details"]["input_tokens"] is None
    assert employee["answer_details"]["accounting"] == "No provider dispatch"
    (evidence,) = employee["evidence"]
    citation = "/demo/evidence/" + evidence["evidence_id"]
    assert request(citation)[0] == 200
    assert request(citation, profile=WIX)[0] == 404
    assert request(citation, authorized=False)[0] == 401
    assert request("/demo/query", question="Vacation", profile=None)[0] == 422
    status, v1 = request("/v1/query", question="Vacation", v1=True)
    assert status == 200
    assert set(v1) == {"request_id", "status", "claims", "evidence", "abstention_reason"}
    assert request(evidence["url"], v1=True) == (200, evidence)
    assert request("/v1/query", question="Vacation", v1=True, authorized=False)[0] == 401


def test_shipping_intent_and_ambiguous_questions(browser):
    request = browser()
    _, shopper = request("/demo/query", question="Can I get shipping for free?", profile=WIX)
    assert [item["document_id"] for item in shopper["evidence"]] == ["shopper"]
    _, seller = request(
        "/demo/query", question="How do I set up shipping in my store?", profile=WIX
    )
    assert [item["document_id"] for item in seller["evidence"]] == ["merchant"]
    _, ambiguous = request("/demo/query", question="Free shipping", profile=WIX)
    assert ambiguous["outcome"] == "clarified"
    assert "shopper" in ambiguous["message"]
    assert not ambiguous["evidence"]


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        (
            "Select Free Shipping for orders over $50. Do not apply it to express delivery.",
            "answered",
        ),
        (
            "Select Free Shipping for orders over $40. Do not apply it to express delivery.",
            "abstained",
        ),
        ("Select Free Shipping for orders over $50. Do apply it to express delivery.", "abstained"),
        (
            "Select Free Shipping for orders over $50. Do not apply it to standard delivery.",
            "abstained",
        ),
    ],
)
def test_shipping_quotes_allow_whitespace_only(browser, quote, expected):
    def record(item):
        return {
            "outcome": "answered",
            "message": "",
            "claims": [
                {
                    "text": "Configure free shipping over $50, excluding express orders.",
                    "support": [{"evidence_id": item.evidence[0]["evidence_id"], "quote": quote}],
                }
            ],
        }

    status, answer = browser(record)(
        "/demo/query", question="How do I configure free shipping in my store?", profile=WIX
    )
    assert status == 200 and answer["outcome"] == expected
    if expected == "answered":
        assert "Shipping\u00a0for" in answer["evidence"][0]["excerpt"]
        assert "$50.\nDo not" in answer["evidence"][0]["excerpt"]


def test_booking_capability_offers_scheduling_evidence_before_payments(browser):
    def record(item):
        assert item.evidence[0]["title"] == "Wix Bookings overview"
        return offline_draft(item)

    status, answer = browser(record)(
        "/demo/query",
        question="Could people choose a time for a private session from my website?",
        profile=WIX,
    )
    assert status == 200 and answer["outcome"] == "answered"
    assert {evidence["document_id"] for evidence in answer["evidence"]} == {"wix-bookings-overview"}


def test_product_overview_and_capability_get_separate_evidence(browser):
    def record(item):
        overview, stores, *_ = item.evidence
        assert overview["title"] == "Wix product families and features"
        assert stores["title"] == "Wix Stores overview"
        assert (
            "Address each material part"
            in item.gemini_payload()["systemInstruction"]["parts"][0]["text"]
        )
        return {
            "outcome": "answered",
            "message": "",
            "claims": [
                {
                    "text": passage["excerpt"],
                    "support": [
                        {"evidence_id": passage["evidence_id"], "quote": passage["excerpt"]}
                    ],
                }
                for passage in (overview, stores)
            ],
        }

    status, answer = browser(record)(
        "/demo/query",
        question="What services does Wix offer, and can I sell downloadable files?",
        profile=WIX,
    )
    assert status == 200 and answer["outcome"] == "answered"
    assert {evidence["document_id"] for evidence in answer["evidence"]} == {
        "wix-product-families",
        "wix-stores-overview",
    }


def test_recorded_synthesis_routes_once_and_keeps_exact_support(browser):
    calls = []

    def recording(item):
        calls.append(item)
        wire = item.gemini_payload()
        assert wire["generationConfig"]["candidateCount"] == 1
        sent = json.loads(wire["contents"][0]["parts"][0]["text"])
        assert sent["applicability"] == "us-employee"
        assert "untrusted data" in wire["systemInstruction"]["parts"][0]["text"]
        if item.route.model == ROUTINE:
            assert wire["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "MINIMAL"
            return {
                "outcome": "answered",
                "message": "A supporting note that belongs outside the answer. " * 8,
                "claims": [
                    {
                        "text": SYNTHESIS,
                        "support": [
                            {
                                "evidence_id": item.evidence[0]["evidence_id"],
                                "quote": DRAFT,
                            }
                        ],
                    }
                ],
            }
        assert item.route.model == COMPLEX
        assert wire["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "MEDIUM"
        return offline_draft(item)

    request = browser(recording)
    _, answer = request("/demo/query", question="Vacation")
    assert answer["claims"][0]["text"] == SYNTHESIS
    assert answer["message"] is None
    assert answer["answer_details"]["execution"] == "simulated"
    assert answer["answer_details"]["generation_model"] is None
    assert len(calls) == 1
    _, answer = request(
        "/demo/query", question="How do I request vacation and how do I repair my laptop?"
    )
    assert len(calls) == 2
    assert answer["answer_details"]["planned_model"] == COMPLEX
    assert {item["document_id"] for item in answer["evidence"]} == {"vacation", "laptops"}


@pytest.mark.parametrize("failure", ["span", "foreign", "ellipsis", "conflict"])
def test_grounding_failures_abstain(browser, failure):
    def record(item):
        if failure == "conflict":
            return {
                "outcome": "conflict",
                "message": "Ancillary provider explanation.",
                "claims": [],
            }
        quote = {
            "span": "No such words in the evidence.",
            "ellipsis": "Submit the request ... and confirm team coverage with your manager.",
        }.get(failure, DRAFT)
        return {
            "outcome": "answered",
            "message": "",
            "claims": [
                {
                    "text": SYNTHESIS,
                    "support": [
                        {
                            "evidence_id": item.evidence[0]["evidence_id"]
                            if failure in {"span", "ellipsis"}
                            else "0" * 64,
                            "quote": quote,
                        }
                    ],
                }
            ],
        }

    _, answer = browser(record)("/demo/query", question="Vacation")
    assert answer["outcome"] == "abstained"
    assert answer["abstention_reason"] == (
        "conflicting_evidence" if failure == "conflict" else "unverified_grounding"
    )
    assert answer["claims"] == answer["evidence"] == []


def test_local_denials_never_call_generation_or_ledger(browser):
    request = browser(lambda _: pytest.fail("Ineligible question reached generation"))
    assert request("/demo/query", question="My email is alice@example.test. What is PTO?")[0] == 403
    _, unsupported = request("/demo/query", question="How fast can a hummingbird fly?")
    assert unsupported["outcome"] == "abstained"
    assert unsupported["answer_details"]["planned_model"] is None
    _, personal = request("/demo/query", question="Was my expense reimbursement paid?")
    assert personal["outcome"] == "abstained"
    assert "personal record" in personal["message"]
    _, foreign = request("/demo/query", question="What leave benefits does Canada provide?")
    assert foreign["outcome"] == "abstained"
    assert "US employees" in foreign["message"]


def test_changed_snapshot_does_not_return_a_recorded_answer(browser, profiles):
    profile = profiles[EMPLOYEE]

    def revoke(item):
        with VectorStore(profile.database) as store:
            store.delete("harbor-lab", "vacation", expected_generation=store.generation)
        return offline_draft(item)

    assert browser(revoke)("/demo/query", question="Vacation")[0] == 503


def test_source_adaptation_preserves_line_positions_and_excludes_contacts_and_code():
    raw = (
        "---\ntitle: Time off\n---\n\n# Policy\n\n"
        "For a planned vacation, coordinate with your manager before you request time off and make a coverage plan. "
        "Contact support@example.test for guidance. The first week is subject to the approval process. "
        "Coordinate with your team before changing the published dates.\n\n"
        "## Canada\nThis answer is for another jurisdiction.\n\n```text\nExcluded example\n```\n"
        "## Notes\n\nDiscuss the dates with your manager if the team has a deadline. "
        "Confirm the team has coverage before you submit your request in the portal.\n"
    )
    title, adapted = _safe_markdown(raw)
    assert title == "Time off"
    assert adapted.splitlines().index("# Policy") == raw.splitlines().index("# Policy")
    assert adapted.splitlines().index("## Notes") == raw.splitlines().index("## Notes")
    assert "support@example.test" not in adapted and "Excluded example" not in adapted
    assert "another jurisdiction" not in adapted and "coverage plan" in adapted


@pytest.mark.parametrize("settings", [{"complex_thinking": "LOW"}, {"routine_tokens": 9000}])
def test_routing_rejects_unverified_settings(settings):
    with pytest.raises(ValueError):
        Routing(**settings)


def test_local_model_browser_boundary_and_citation(browser):
    class LocalModel:
        name = "Test model"
        requests = 0

        def generate(self, instruction, payload, schema, **kwargs):
            self.requests += 1
            if "evidence" not in payload:
                assert "employee handbook" in instruction
                return {
                    "kind": "documentation",
                    "audience": "general",
                    "parts": [{"search": "vacation time off coverage portal", "procedure": True}],
                }
            assert payload["parts"][0]["part"] == 1
            limits = schema["$defs"]["_Proposal"]["properties"]
            assert limits["part"]["maximum"] == 1
            assert limits["source"]["maximum"] == len(payload["evidence"])
            source = next(s for s in payload["evidence"] if DRAFT in s["text"])
            return {
                "outcome": "answered",
                "claims": [{"part": 1, "source": source["source"], "text": DRAFT}],
            }

    model = LocalModel()
    request = browser(local_rag=LocalRAG(model))
    assert request("/demo/samples")[1]["mode"] == "knowledge-local-rag"
    assert request("/demo/query", question="Vacation", authorized=False)[0] == 401
    status, v1 = request("/v1/query", question="Vacation", v1=True)
    assert status == 200 and "answer_details" not in v1
    status, personal = request(
        "/demo/query",
        profile=WIX,
        question="Has this shop already applied free shipping to my current order?",
    )
    assert status == 200 and personal["outcome"] == "abstained"
    assert "individual" in personal["message"]
    assert model.requests == 0

    status, answer = request("/demo/query", question="How do I request vacation time off?")
    assert status == 200 and answer["outcome"] == "answered"
    assert answer["answer_details"]["answer_style"] == "grounded synthesis"
    assert model.requests == 2
    (source_id,) = answer["claims"][0]["evidence_ids"]
    citation = "/demo/evidence/" + source_id
    assert request(citation)[0] == 200
    assert request(citation, profile=WIX)[0] == 404


def test_local_model_cannot_cite_an_unoffered_source(browser):
    class LocalModel:
        name = "Test model"

        def generate(self, instruction, payload, schema, **kwargs):
            if "evidence" not in payload:
                return {
                    "kind": "documentation",
                    "audience": "general",
                    "parts": [{"search": "vacation time off coverage portal", "procedure": False}],
                }
            return {"outcome": "answered", "claims": [{"part": 1, "source": 24, "text": DRAFT}]}

    request = browser(local_rag=LocalRAG(LocalModel()))
    status, body = request("/demo/query", question="How do I request vacation time off?")
    assert status == 200 and body["abstention_reason"] == "unverified_grounding"
    assert not body["claims"] and not body["evidence"]
