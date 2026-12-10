"""Trusted operator build command and loopback demo launcher."""

import argparse
import logging
import sqlite3
from pathlib import Path

import uvicorn

from .api import DemoConfig, create_app
from .campaign import HostedRuntime
from .egress import CampaignFailure
from .embeddings import OfflineEmbedding
from .retrieval import VectorStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("corpus", type=Path)
    build.add_argument("database", type=Path)
    hosted_build = commands.add_parser("build-hosted")
    hosted_build.add_argument("database", type=Path)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.command == "build":
        with VectorStore(args.database) as store:
            generation = store.publish(args.corpus, expected_generation=store.generation)
            index = store.build_index(OfflineEmbedding(), expected_generation=generation)
        print(f"Published corpus generation {generation}, index generation {index}")
        return

    if args.command == "build-hosted":
        try:
            runtime = HostedRuntime.from_env()
            with runtime.transport.ledger.operation():
                index = runtime.index(args.database)
        except (CampaignFailure, ValueError) as exc:
            parser.error(str(exc))
        except sqlite3.Error:
            parser.error("Campaign database is unavailable")
        print(f"Published campaign index generation {index}")
        return

    try:
        app = create_app(DemoConfig.from_env())
    except (CampaignFailure, ValueError) as exc:
        parser.error(str(exc))
    except sqlite3.Error:
        parser.error("Campaign ledger is unavailable")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("eka.runtime").setLevel(logging.INFO)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
        timeout_keep_alive=5,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
