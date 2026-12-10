"""Start the normal loopback application with a disposable, offline Gemini mock."""

import os
import socket
from pathlib import Path

import uvicorn

from src.eka.api import DemoConfig, create_app
from src.eka.campaign import Campaign, HostedRuntime
from src.eka.campaign_transport import CampaignTransport, UsageLedger
from src.eka.evaluate_hosted import mock_wire


def main():
    directory = Path(os.environ["EKA_BROWSER_WORKDIR"])
    campaign = Campaign()
    ledger = UsageLedger(directory / "usage.db", campaign)
    runtime = HostedRuntime(campaign, CampaignTransport(ledger, mock_wire, interval=0))
    config = DemoConfig(
        "test",
        directory / "index.db",
        campaign.manifest["browser_demo"]["principal"],
        os.environ["EKA_BROWSER_TOKEN"],
        provider="gemini",
    )
    runtime.index(config.database)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        (directory / "app-port").write_text(str(listener.getsockname()[1]))
        uvicorn.Server(
            uvicorn.Config(
                create_app(config, hosted=runtime), proxy_headers=False, access_log=False
            )
        ).run(sockets=[listener])


if __name__ == "__main__":
    main()
