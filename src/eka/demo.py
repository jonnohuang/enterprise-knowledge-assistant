"""Trusted operator build command and loopback demo launcher."""

import argparse
import logging
from pathlib import Path

import uvicorn

from .api import DemoConfig, create_app
from .embeddings import OfflineEmbedding
from .retrieval import VectorStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("corpus", type=Path)
    build.add_argument("database", type=Path)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.command == "build":
        with VectorStore(args.database) as store:
            generation = store.publish(args.corpus, expected_generation=store.generation)
            index = store.build_index(OfflineEmbedding(), expected_generation=generation)
        print(f"Published corpus generation {generation}, index generation {index}")
        return

    try:
        app = create_app(DemoConfig.from_env())
    except ValueError as exc:
        parser.error(str(exc))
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
