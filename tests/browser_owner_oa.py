"""Serve the owner UI for the credential-free Chromium acceptance regression."""

import os
import socket
from contextlib import closing
from pathlib import Path

import uvicorn

from src.eka.api import DemoConfig, create_app
from src.eka.framework_recovery import FrameworkRecovery
from src.eka.knowledge import EMPLOYEE
from tests.test_framework_grounded import CONDITIONAL_ONBOARDING, INDEXES, PROFILES, Recording


def main():
    directory = Path(os.environ["EKA_BROWSER_WORKDIR"])
    natural = os.environ.get("EKA_BROWSER_MODE") == "framework-product-ux"
    engine = FrameworkRecovery(
        directory / "framework-grounded-recording",
        surface="browser",
        release=PROFILES,
        gemini_indexes=INDEXES,
        gemini_fixture=Recording(EMPLOYEE, CONDITIONAL_ONBOARDING, "Day 1: Getting Started"),
        grounded=True,
        natural_recording=natural,
    )
    try:
        if not natural:
            with closing(engine.control.usage.connect()) as db, db:
                db.executemany(
                    "INSERT INTO framework_query(request_id, surface, status) VALUES (?, 'browser', 403)",
                    (
                        (f"fixture-{index}",)
                        for index in range(engine.control.scope.query_limit - 2)
                    ),
                )
        app = create_app(
            DemoConfig("test", engine.database, "aster-operator", os.environ["EKA_BROWSER_TOKEN"]),
            recovery=engine,
        )
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            (directory / "app-port").write_text(str(listener.getsockname()[1]))
            uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False)).run(
                sockets=[listener]
            )
    finally:
        engine.close()


if __name__ == "__main__":
    main()
