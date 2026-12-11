"""Trusted operator build command and loopback demo launcher."""

import argparse
import logging
import socket
import sqlite3
from ipaddress import IPv4Address
from pathlib import Path

import uvicorn

from .api import DemoConfig, create_app
from .campaign import HostedRuntime
from .egress import CampaignFailure
from .embeddings import OfflineEmbedding
from .portfolio_hosted import PortfolioCatalog, PortfolioRuntime
from .retrieval import VectorStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("corpus", type=Path)
    build.add_argument("database", type=Path)
    hosted_build = commands.add_parser("build-hosted")
    hosted_build.add_argument("database", type=Path)
    portfolio_build = commands.add_parser("build-portfolio-hosted")
    portfolio_build.add_argument("database", type=Path)
    commands.add_parser("review-portfolio-hosted")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--host", type=IPv4Address, default="127.0.0.1")
    serve.add_argument("--forward-peer", type=IPv4Address)
    serve.add_argument("--listener-fd", type=int, help=argparse.SUPPRESS)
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

    if args.command == "review-portfolio-hosted":
        packet = PortfolioCatalog()
        print(f"Packet SHA-256 {packet.packet_sha256}")
        print(f"{len(packet.documents)} reviewed excerpts, {len(packet.approvals)} exact questions")
        return

    if args.command == "build-portfolio-hosted":
        try:
            PortfolioRuntime.from_env().prepare(args.database)
        except (CampaignFailure, ValueError) as exc:
            parser.error(getattr(exc, "reason", str(exc)))
        except sqlite3.Error:
            parser.error("Shared ledger or customer index is unavailable")
        print("Customer Gemini index is ready")
        return

    try:
        if not args.host.is_loopback and args.forward_peer is None:
            parser.error("A non-loopback demo listener requires an explicit --forward-peer")
        app = create_app(
            DemoConfig.from_env(),
            forward_peer=str(args.forward_peer) if args.forward_peer else None,
        )
    except (CampaignFailure, ValueError) as exc:
        parser.error(str(exc))
    except sqlite3.Error:
        parser.error("Campaign ledger is unavailable")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("eka.runtime").setLevel(logging.INFO)
    options = dict(
        host=str(args.host),
        port=args.port,
        proxy_headers=False,
        access_log=False,
        timeout_keep_alive=5,
        timeout_graceful_shutdown=5,
    )
    if args.listener_fd is None:
        uvicorn.run(app, **options)
    else:
        with socket.socket(fileno=args.listener_fd) as listener:
            uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=[listener])


if __name__ == "__main__":
    main()
