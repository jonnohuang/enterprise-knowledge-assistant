"""Serve the R3 test fixture over localhost with a recording-only wire."""

import os
import socket
from pathlib import Path

import pytest
import uvicorn
from test_portfolio_r2 import mock_portfolio

from eka.api import DemoConfig, create_app
from eka.portfolio_hosted import PRINCIPAL


def choose(question):
    if "guarantee" in question.lower():
        return "wix-propagation", ()
    if "logging" in question.lower():
        return "tech-atlas-logging", ("tech-atlas-logging",)
    return "wix-nameservers", ("wix-nameservers", "wix-pointing")


def main():
    directory = Path(os.environ["EKA_BROWSER_WORKDIR"])
    with pytest.MonkeyPatch.context() as patch:
        state = mock_portfolio(directory, patch, expanded=True)
        state.choose_query = choose
        app = create_app(
            DemoConfig(
                "test",
                state.database,
                PRINCIPAL,
                os.environ["EKA_BROWSER_TOKEN"],
                provider="gemini-portfolio-r3",
            ),
            hosted=state.runtime,
        )
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            (directory / "app-port").write_text(str(listener.getsockname()[1]))
            uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False)).run(
                sockets=[listener]
            )


if __name__ == "__main__":
    main()
