#!/bin/sh
# Exercise the private cloud HTTP boundary in an isolated container.
set -eu
image="${1:-eka:offline}"
container="eka-cloud-smoke-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
trap 'docker rm -f "$container" >/dev/null 2>&1 || :' EXIT
export EKA_DEMO_TOKEN
EKA_DEMO_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker run -d --name "$container" --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges -e EKA_DEMO_TOKEN \
    -e EKA_CLOUD_HOST=eka-123456789.us-central1.run.app -e PORT=8080 "$image" serve-cloud >/dev/null
docker exec -i "$container" /opt/eka/bin/python - <<'PY'
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

assert os.getuid() == 10001
host = "eka-123456789.us-central1.run.app"
token = os.environ["EKA_DEMO_TOKEN"]

def request(path, status=200, *, hostname=host, access=None, question=None):
    headers = {"Host": hostname, "Content-Type": "application/json"}
    if access:
        headers["X-EKA-Access"] = access
    data = json.dumps({"question": question}).encode() if question else None
    try:
        response = urlopen(Request("http://127.0.0.1:8080" + path, data=data, headers=headers), timeout=1)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (path, response.status, status)
        return json.load(response)

for attempt in range(25):
    try:
        assert request("/readyz") == {"status": "ready"}
        break
    except URLError:
        if attempt == 24:
            raise
        time.sleep(.2)

request("/healthz", 403, hostname="evil.invalid")
request("/demo/session", 404)
question = "Who manages DNS with Wix nameservers versus pointing?"
request("/demo/query", 401, question=question)
answer = request("/demo/query", access=token, question=question)
assert answer["status"] == "answered" and len(answer["evidence"]) == 2
evidence_id = answer["evidence"][0]["evidence_id"]
request("/demo/evidence/" + evidence_id, 401)
assert request("/demo/evidence/" + evidence_id, access=token)["evidence_id"] == evidence_id
print("Offline cloud snapshot and browser access checks passed")
PY
