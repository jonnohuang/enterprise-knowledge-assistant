#!/bin/sh
# Run from the repository root. All writes go to a disposable named volume.
set -eu
image="${1:-eka:offline}"
corpus="$(pwd)/data/synthetic/ag-100"
suffix="$(python3 -c 'from uuid import uuid4; print(uuid4().hex)')"
volume="eka-smoke-$suffix"
container="eka-smoke-$suffix"
export EKA_MODE=demo EKA_DEMO_PRINCIPAL=aster-operator
EKA_DEMO_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export EKA_DEMO_TOKEN
python_path=/opt/eka/bin/python

cleanup() {
    result=$?
    if [ "$result" -ne 0 ]; then
        docker logs "$container" >&2 || :
    fi
    docker rm -f "$container" >/dev/null 2>&1 || :
    docker volume rm "$volume" >/dev/null 2>&1 || :
    return "$result"
}
trap cleanup EXIT
docker volume create "$volume" >/dev/null

start() {
    docker run -d --name "$container" --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges --mount "type=volume,source=$volume,target=/var/lib/eka,readonly" \
        -e EKA_MODE -e EKA_DEMO_PRINCIPAL -e EKA_DEMO_TOKEN "$image" >/dev/null
}

stop() {
    docker stop --time 10 "$container" >/dev/null
    code="$(docker inspect --format '{{.State.ExitCode}}' "$container")"
    case "$code" in 0|143) ;; *) exit 1 ;; esac
    docker logs "$container" 2>&1 | grep -q 'Application shutdown complete'
}

probe() {
    program="$(cat <<'PY'
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

assert os.getuid() == os.getgid() == 10001
assert not os.access("/var/lib/eka", os.W_OK)
assert not os.path.exists("/var/run/docker.sock")
mode = sys.argv[1]
token = os.environ["EKA_DEMO_TOKEN"]
question = b'{"question":"What does E42 mean?","firmware":"2.3"}'


def request(path, status=200, data=None, credential=token, host="127.0.0.1:8000"):
    req = Request(
        "http://127.0.0.1:8000" + path,
        data=data,
        headers={"Authorization": "Bearer " + credential, "Content-Type": "application/json", "Host": host},
    )
    try:
        response = urlopen(req, timeout=2)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (path, response.status, status)
        assert response.headers["Cache-Control"] == "no-store"
        return response.read()


for attempt in range(50):
    try:
        assert json.loads(request("/healthz")) == {"status": "alive"}
        break
    except URLError:
        if attempt == 49:
            raise
        time.sleep(0.1)

if mode == "empty":
    request("/readyz", 503)
    sys.exit()
assert json.loads(request("/readyz")) == {"status": "ready"}
if mode == "stale":
    request(sys.argv[2], 404)
    sys.exit()
assert b'id="query"' in request("/")
assert b"showEvidence" in request("/ui.js")
request("/v1/query", 401, data=question, credential="smoke-denied")
request("/healthz", 403, host="outside.invalid")
answer = json.loads(request("/v1/query", data=question))
assert answer["status"] == "answered" and answer["claims"]
item = answer["evidence"][0]
assert json.loads(request(item["url"])) == item
assert item["document_id"] == "e42-firmware-23"
abstention = json.loads(request("/v1/query", data=b'{"question":"What is the warranty?"}'))
assert abstention["status"] == "abstained" and abstention["evidence"] == []
print(item["url"])
PY
)"
    docker exec "$container" "$python_path" -c "$program" "$@"
}

start
probe empty
stop
docker rm "$container" >/dev/null

docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --mount "type=volume,source=$volume,target=/var/lib/eka" \
    --mount "type=bind,source=$corpus,target=/corpus,readonly" \
    "$image" build /corpus /var/lib/eka/corpus.db
start
citation="$(probe ready)"
stop
docker start "$container" >/dev/null
test "$(probe ready)" = "$citation"
stop
docker rm "$container" >/dev/null
start
test "$(probe ready)" = "$citation"
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --mount "type=volume,source=$volume,target=/var/lib/eka" \
    --entrypoint "$python_path" "$image" -c '
from pathlib import Path
from src.eka.embeddings import OfflineEmbedding
from src.eka.retrieval import VectorStore
with VectorStore(Path("/var/lib/eka/corpus.db")) as store:
    generation = store.delete("harbor-lab", "e42-firmware-23", expected_generation=store.generation)
    store.build_index(OfflineEmbedding(), expected_generation=generation)
'
probe stale "$citation"
stop
docker logs "$container" 2>&1 | grep -q '"event": "outcome"'
if docker logs "$container" 2>&1 | grep -Eq 'What does E42 mean|older port map|smoke-denied|Harbor Lab'; then
    exit 1
fi
docker image inspect --format 'Passed application smoke on {{.Os}}/{{.Architecture}} {{.Id}}' "$image"
