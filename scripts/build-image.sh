#!/bin/sh
# Run from the repository root with pinned uv and Python.
set -eu
docker_arch="$(docker version --format '{{.Server.Arch}}')"
case "$docker_arch" in
    amd64) wheel_arch=x86_64 ;;
    arm64) wheel_arch=aarch64 ;;
    *) printf 'Unsupported Docker architecture: %s\n' "$docker_arch" >&2; exit 1 ;;
esac
context="$(mktemp -d)"
trap 'rm -rf "$context"' EXIT
uv export --locked --offline --no-dev --no-emit-project --output-file "$context/requirements.txt"
python3.14 -m pip download --disable-pip-version-check --only-binary=:all: --require-hashes \
    --platform "manylinux_2_28_$wheel_arch" --platform "manylinux_2_17_$wheel_arch" \
    --implementation cp --python-version 3.14 --abi cp314 \
    --dest "$context/wheels" --requirement "$context/requirements.txt"
cp Dockerfile .dockerignore pyproject.toml uv.lock "$context/"
mkdir -p "$context/src/eka" "$context/data/corrective"
cp data/corrective/profiles.lock.json "$context/data/corrective/"
cp src/eka/*.py "$context/src/eka/"
cp -R src/eka/ui src/eka/portfolio_data src/eka/framework_badge "$context/src/eka/"
docker build --platform "linux/$docker_arch" --network none --tag "${1:-eka:offline}" "$context"
