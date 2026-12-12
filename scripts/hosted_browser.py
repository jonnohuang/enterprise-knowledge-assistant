"""Start the normal loopback application with a disposable, offline Gemini mock."""

import os
import socket
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import uvicorn

from scripts.build_preview import build
from src.eka.api import DemoConfig, create_app
from src.eka.campaign import Campaign, HostedRuntime
from src.eka.campaign_transport import CampaignTransport, UsageLedger
from src.eka.embeddings import OfflineEmbedding
from src.eka.evaluate_hosted import mock_wire
from src.eka.knowledge import EMPLOYEE
from src.eka.knowledge_profiles import load_engine
from src.eka.portfolio_demo import prepare_portfolio
from src.eka.portfolio_scale import build_release
from src.eka.retrieval import VectorStore


def main():
    directory = Path(os.environ["EKA_BROWSER_WORKDIR"])
    mode = os.getenv("EKA_BROWSER_MODE")
    if mode in {"preview", "portfolio-preview"}:
        site = directory / "project"
        build(site, legacy=mode == "preview")
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=directory)
        ) as server:
            (directory / "app-port").write_text(str(server.server_port))
            server.serve_forever()
        return
    runtime = None
    knowledge = None
    release = None
    database = directory / "index.db"
    if mode == "corrective":
        knowledge = load_engine(Path(os.environ["EKA_BROWSER_KNOWLEDGE"]).resolve())
        database = knowledge.profiles[EMPLOYEE].database
    elif mode == "portfolio":
        prepare_portfolio(database)
    elif mode == "portfolio-scale":
        release = directory / "scale-release"
        sources = Path("data/portfolio-scale/expanded")
        build_release(sources / "review.json", sources, release)
        database = release / "index.db"
    elif mode == "offline":
        with VectorStore(database) as store:
            generation = store.publish(
                Path("data/synthetic/ag-100").resolve(), expected_generation=0
            )
            store.build_index(OfflineEmbedding(), expected_generation=generation)
    else:
        campaign = Campaign()
        ledger = UsageLedger(directory / "usage.db", campaign)
        runtime = HostedRuntime(campaign, CampaignTransport(ledger, mock_wire, interval=0))
        runtime.index(database)
    config = DemoConfig(
        "test",
        database,
        "aster-operator",
        os.environ["EKA_BROWSER_TOKEN"],
        provider="offline" if runtime is None else "gemini",
        browser_sessions=True,
        portfolio=mode in {"portfolio", "portfolio-scale"},
        portfolio_release=release,
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        (directory / "app-port").write_text(str(listener.getsockname()[1]))
        uvicorn.Server(
            uvicorn.Config(
                create_app(config, hosted=runtime, knowledge=knowledge),
                proxy_headers=False,
                access_log=False,
            )
        ).run(sockets=[listener])


if __name__ == "__main__":
    main()
