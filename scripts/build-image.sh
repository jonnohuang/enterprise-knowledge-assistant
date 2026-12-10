#!/bin/sh
# Run from the repository root with pinned uv and Python for the target architecture.
set -eu
context="$(mktemp -d)"
trap 'rm -rf "$context"' EXIT
uv export --locked --offline --no-dev --no-emit-project --output-file "$context/requirements.txt"
python3.14 -m pip download --disable-pip-version-check --only-binary=:all: --require-hashes \
    --dest "$context/wheels" --requirement "$context/requirements.txt"
cp Dockerfile .dockerignore pyproject.toml uv.lock "$context/"
mkdir -p "$context/src/eka"
cp src/eka/*.py "$context/src/eka/"
cp -R src/eka/ui "$context/src/eka/"
docker build --network none --tag "${1:-eka:offline}" "$context"
