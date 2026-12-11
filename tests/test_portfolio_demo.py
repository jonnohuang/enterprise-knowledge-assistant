import json
from hashlib import sha256
from secrets import token_urlsafe

from test_api import exchange

from eka.api import DemoConfig, create_app
from eka.embeddings import OfflineEmbedding
from eka.portfolio_demo import CORPUS, prepare_portfolio
from eka.retrieval import VectorStore


def test_portfolio_answers_and_rechecks_citations(tmp_path):
    database = tmp_path / "portfolio.db"
    prepare_portfolio(database)
    token = token_urlsafe()
    app = create_app(DemoConfig("test", database, "aster-operator", token, portfolio=True))

    def request(path, payload=None):
        status, headers, body = exchange(
            app,
            path,
            method="POST" if payload else "GET",
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            chunks=[json.dumps(payload).encode()] if payload else [],
        )
        assert headers[b"cache-control"] == b"no-store"
        return status, json.loads(body)

    catalog = json.loads((CORPUS / "guide.json").read_text())
    previous = json.loads((CORPUS.parents[2] / "preview/replay-v2.json").read_text())["results"]
    assert [len(scenario["questions"]) for scenario in catalog] == [7, 7]
    for scenario in catalog:
        for item in scenario["questions"]:
            status, answer = request("/v1/query", {"question": item["question"]})
            assert status == 200
            baseline = previous.get(item["question"], {}).get("evidence", [])
            sources = [
                (part["document_id"], sha256(part["excerpt"].encode()).hexdigest())
                for part in baseline
            ]
            if not sources:
                assert answer["status"] == "abstained"
                assert answer["claims"] == answer["evidence"] == []
                continue
            assert answer["status"] == "answered"
            evidence = {item["evidence_id"]: item for item in answer["evidence"]}
            assert len(answer["claims"]) == len(sources)
            for claim, (document, digest) in zip(answer["claims"], sources, strict=True):
                (key,) = claim["evidence_ids"]
                item = evidence[key]
                assert (item["document_id"], sha256(item["excerpt"].encode()).hexdigest()) == (
                    document,
                    digest,
                )
                assert request(item["url"]) == (200, item)
                assert claim["text"] == item["excerpt"]

    multi = catalog[0]["questions"][1]["question"]
    payload = {"question": multi}
    _, before = request("/v1/query", payload)
    assert (
        request("/v1/query", {"question": multi.rstrip("?") + " during an outage?"})[1]["status"]
        == "abstained"
    )
    with VectorStore(database) as store:
        generation = store.delete(
            "harbor-lab", "wix-pointing", expected_generation=store.generation
        )
        store.build_index(OfflineEmbedding(), expected_generation=generation)
    for item in before["evidence"]:
        assert request(item["url"])[0] == 404
    assert request("/v1/query", payload)[1]["status"] == "abstained"


def test_recorded_portfolio_is_reproducible_and_public(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(CORPUS.parents[2]))
    from scripts.build_preview import FIXTURE, STANDALONE, build, capture, standalone_html

    saved = json.loads(FIXTURE.read_text())
    assert json.loads(json.dumps(capture())) == saved
    assert STANDALONE.read_bytes() == standalone_html().encode("utf-8")
    build(tmp_path)
    assert {path.name for path in tmp_path.iterdir()} == {
        "index.html",
        "ui.css",
        "ui.js",
        "replay.js",
        "replay.json",
        "data-notices.txt",
        ".nojekyll",
    }
    artifact = (tmp_path / "replay.json").read_text()
    for private in ("demo-escalation", "request_id", "aster-escalation", "network-oncall"):
        assert private not in artifact


def test_portfolio_provenance_binds_local_sources_and_egress_subset():
    manifest = json.loads((CORPUS / "manifest.json").read_text())
    provenance = json.loads((CORPUS / "provenance.json").read_text())
    packet = json.loads((CORPUS / provenance["outbound_packet"]).read_text())
    reviewed = {row["document_id"]: row for row in provenance["documents"]}
    assert set(reviewed) == {row["document_id"] for row in manifest["documents"]}
    assert len(packet["documents"]) == 6
    assert len([q for cases in packet["scenarios"].values() for q in cases]) == 6
    for doc_id, row in reviewed.items():
        assert sha256((CORPUS / row["file"]).read_bytes()).hexdigest() == row["local_sha256"]
        assert row["outbound"]["reviewed_packet_sha256_input"] == packet["documents"].get(doc_id)
        assert row["licensing"]["notices"] and row["privacy"]
