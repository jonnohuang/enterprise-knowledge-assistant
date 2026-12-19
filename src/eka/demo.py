"""Trusted operator build command and loopback demo launcher."""

import argparse
import logging
import os
import socket
import sqlite3
from ipaddress import IPv4Address
from pathlib import Path
from secrets import token_urlsafe

import uvicorn

from .api import DemoConfig, create_app
from .campaign import HostedRuntime
from .egress import CampaignFailure
from .embeddings import OfflineEmbedding
from .portfolio_demo import prepare_portfolio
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
    snapshot = commands.add_parser("build-portfolio-snapshot")
    snapshot.add_argument("database", type=Path)
    commands.add_parser("serve-cloud")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--host", type=IPv4Address, default="127.0.0.1")
    serve.add_argument("--forward-peer", type=IPv4Address)
    serve.add_argument("--listener-fd", type=int, help=argparse.SUPPRESS)
    serve.add_argument("--framework-recording-state", type=Path)
    serve.add_argument("--framework-surface", choices=("browser", "bearer"))
    serve.add_argument(
        "--framework-profiles", type=Path, help="Verified offline customer profile release"
    )
    serve.add_argument("--framework-bearer-profile", choices=("employee-knowledge", "wix-support"))
    serve.add_argument("--framework-gemini-indexes", type=Path)
    provider = serve.add_mutually_exclusive_group()
    provider.add_argument("--framework-gemini-scope", type=Path)
    provider.add_argument("--framework-vertex-scope", type=Path)
    provider.add_argument("--framework-grounded-recording", type=Path)
    serve.add_argument("--framework-principal", choices=("aster-operator", "aster-escalation"))
    serve.add_argument("--knowledge-profiles", type=Path, help="Local corrective knowledge release")
    serve.add_argument("--local-rag", type=Path, help="Pinned local inference artifact manifest")
    providers = serve.add_mutually_exclusive_group()
    providers.add_argument(
        "--anthropic-scope", type=Path, help="Private Anthropic processing approval"
    )
    providers.add_argument("--gemini-scope", type=Path, help="Private Gemini processing approval")
    serve.add_argument("--gemini-indexes", type=Path, help="Existing reviewed Gemini index root")
    serve.add_argument(
        "--knowledge-hosted-indexes",
        type=Path,
        help="Approved private corrective hosted staging root",
    )
    serve.add_argument("--knowledge-phase", choices=("engineering", "owner"), default="engineering")
    args = parser.parse_args()

    if args.command == "build-portfolio-snapshot":
        prepare_portfolio(args.database)
        with sqlite3.connect(args.database) as database:
            database.execute("PRAGMA journal_mode=DELETE")
        return

    if args.command == "serve-cloud":
        try:
            port = int(os.environ.get("PORT", "8080"))
            if not 1024 <= port <= 65535 or os.getenv("EKA_PROVIDER", "offline") != "offline":
                raise ValueError("Invalid offline Cloud Run configuration")
            config = DemoConfig(
                "demo",
                Path("/opt/eka-data/portfolio.db"),
                "aster-operator",
                os.environ.get("EKA_DEMO_TOKEN", ""),
                portfolio=True,
            )
            app = create_app(config, cloud_host=os.environ.get("EKA_CLOUD_HOST", ""))
        except ValueError as exc:
            parser.error(str(exc))
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=port,
            proxy_headers=False,
            access_log=False,
            timeout_keep_alive=5,
            timeout_graceful_shutdown=5,
        )
        return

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

    local_model = None
    recovery = None
    public_scope = args.gemini_scope or args.anthropic_scope
    try:
        if (args.framework_recording_state is None) != (args.framework_surface is None):
            parser.error("Framework recording requires its state directory and explicit surface")
        if args.framework_recording_state is None and any(
            value is not None
            for value in (
                args.framework_profiles,
                args.framework_bearer_profile,
                args.framework_principal,
                args.framework_gemini_indexes,
                args.framework_gemini_scope,
                args.framework_vertex_scope,
                args.framework_grounded_recording,
            )
        ):
            parser.error("Framework profile options require the explicit recording mode")
        if args.framework_recording_state is not None:
            if (
                not args.host.is_loopback
                or any(
                    value is not None
                    for value in (
                        args.forward_peer,
                        args.listener_fd,
                        args.knowledge_profiles,
                        args.local_rag,
                        public_scope,
                        args.gemini_indexes,
                        args.knowledge_hosted_indexes,
                    )
                )
                or os.getenv("EKA_PROVIDER", "offline") != "offline"
            ):
                parser.error("Framework recording requires its isolated loopback configuration")
            if not os.environ.get("EKA_DEMO_TOKEN"):
                parser.error("Framework recording requires a local access token")
        if args.local_rag is not None and (
            args.knowledge_profiles is None
            or args.knowledge_hosted_indexes is not None
            or (not args.host.is_loopback and public_scope is None)
            or (args.forward_peer is not None and public_scope is None)
            or args.listener_fd is not None
            or os.getenv("EKA_PROVIDER", "offline") != "offline"
        ):
            parser.error("Local RAG requires loopback, local profiles and offline configuration")
        if (args.gemini_scope is None) != (args.gemini_indexes is None):
            parser.error("Gemini requires both its private scope and the existing semantic indexes")
        if public_scope is not None and (
            args.knowledge_profiles is None
            or args.knowledge_hosted_indexes is not None
            or args.listener_fd is not None
            or os.getenv("EKA_PROVIDER", "offline") != "offline"
            or not os.environ.get("EKA_DEMO_TOKEN")
        ):
            parser.error("Live generation requires curated profiles and a private browser token")
        if not args.host.is_loopback and args.forward_peer is None:
            parser.error("A non-loopback demo listener requires an explicit --forward-peer")
        if args.knowledge_hosted_indexes is not None and args.knowledge_profiles is None:
            parser.error("Hosted corrective execution requires the pinned local profiles")
        forward_peer = str(args.forward_peer) if args.forward_peer else None
        if args.framework_recording_state is not None:
            from .framework_grounded import recorded_responses
            from .framework_recovery import FrameworkRecovery

            fixture = (
                recorded_responses(args.framework_grounded_recording)
                if args.framework_grounded_recording is not None
                else None
            )
            principal = args.framework_principal or "aster-operator"
            recovery = FrameworkRecovery(
                args.framework_recording_state,
                surface=args.framework_surface,
                release=args.framework_profiles,
                bearer_profile=args.framework_bearer_profile or "employee-knowledge",
                principal=principal,
                gemini_indexes=args.framework_gemini_indexes,
                gemini_scope=args.framework_gemini_scope,
                vertex_scope=args.framework_vertex_scope,
                gemini_fixture=fixture,
                grounded=fixture is not None,
            )
            config = DemoConfig("demo", recovery.database, principal, os.environ["EKA_DEMO_TOKEN"])
            app = create_app(config, recovery=recovery)
        elif args.knowledge_profiles is not None:
            from .knowledge import EMPLOYEE
            from .knowledge_profiles import load_engine

            backend = None
            token = os.environ.get("EKA_DEMO_TOKEN")
            if args.knowledge_hosted_indexes is not None:
                from .knowledge_hosted import ALLOWANCE, CorrectiveRuntime

                if not token or ALLOWANCE is None:
                    parser.error(
                        "A private access token and separately published corrective grant are required"
                    )
                indexes = {
                    name: args.knowledge_hosted_indexes.resolve() / name / "index.db"
                    for name, _, _ in ALLOWANCE.scopes
                }
                backend = CorrectiveRuntime.from_env(args.knowledge_phase, indexes)
            local_rag = None
            if args.local_rag is not None:
                from .local_model import LocalQwen
                from .local_rag import LocalRAG

                local_model = LocalQwen(args.local_rag)
                local_rag = LocalRAG(local_model)
            public_generation = None
            if args.gemini_scope is not None:
                from .knowledge_gemini import GeminiKnowledge

                public_generation = GeminiKnowledge.open(
                    args.gemini_scope.absolute(), args.gemini_indexes
                )
            elif args.anthropic_scope is not None:
                from .knowledge_anthropic import AnthropicKnowledge

                public_generation = AnthropicKnowledge.open(args.anthropic_scope.absolute())
            knowledge = load_engine(
                args.knowledge_profiles.resolve(),
                hosted=backend,
                local_rag=local_rag,
                public_generation=public_generation,
            )
            knowledge.ready()
            config = DemoConfig(
                "demo",
                knowledge.profiles[EMPLOYEE].database,
                "aster-operator",
                token or token_urlsafe(32),
                browser_sessions=backend is None and public_generation is None,
            )
            app = create_app(config, forward_peer=forward_peer, knowledge=knowledge)
        else:
            app = create_app(DemoConfig.from_env(), forward_peer=forward_peer)
    except (CampaignFailure, ValueError) as exc:
        if local_model is not None:
            local_model.close()
        if recovery is not None:
            recovery.close()
        parser.error(str(exc))
    except sqlite3.Error:
        if local_model is not None:
            local_model.close()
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
    try:
        if args.listener_fd is None:
            uvicorn.run(app, **options)
        else:
            with socket.socket(fileno=args.listener_fd) as listener:
                uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=[listener])
    finally:
        if local_model is not None:
            local_model.close()
        if recovery is not None:
            recovery.close()


if __name__ == "__main__":
    main()
