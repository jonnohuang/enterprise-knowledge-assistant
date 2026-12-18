"""Confirm the launched guest child owns loopback and serves the readiness endpoint."""

import argparse
import http.client
import json
import os
import time
from pathlib import Path

PORT = 18971
LISTENER = f"0100007F:{PORT:04X}"


def owns_listener(process):
    inodes = set()
    for descriptor in (process / "fd").iterdir():
        try:
            value = os.readlink(descriptor)
        except FileNotFoundError:
            continue
        if value.startswith("socket:["):
            inodes.add(value[8:-1])
    for row in (process / "net/tcp").read_text().splitlines()[1:]:
        fields = row.split()
        if fields[1] == LISTENER and fields[3] == "0A" and fields[9] in inodes:
            return True
    return False


def ready():
    client = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
    try:
        client.request("GET", "/readyz")
        reply = client.getresponse()
        return reply.status == 200 and json.loads(reply.read(4096)) == {"status": "ready"}
    except OSError, http.client.HTTPException, ValueError:
        return False
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int)
    args = parser.parse_args()
    child = Path("/proc") / str(args.pid)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            if owns_listener(child) and ready():
                return
        except FileNotFoundError:
            break
        time.sleep(0.25)
    parser.exit(
        1, "Guest application exited or did not own a ready loopback listener on port 18971.\n"
    )


if __name__ == "__main__":
    main()
