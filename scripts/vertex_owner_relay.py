"""Forward the private owner browser to eka-dev over the existing sbx Unix socket route."""

import argparse
import io
import os
import re
import shutil
import subprocess
from http.client import HTTPException, HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 18971
AUTHORITY = f"{HOST}:{PORT}"
ORIGIN = f"http://{AUTHORITY}"
BODY_LIMIT = 16 * 1024  # Match EKA's HTTP query body limit.
REPLY_LIMIT = 2 * 1024 * 1024
PUBLIC_GET = frozenset(
    {
        "/",
        "/ui.js",
        "/ui.css",
        "/data-notices.txt",
        "/healthz",
        "/readyz",
        "/demo/profile",
        "/demo/samples",
    }
)
BROWSER_GET = frozenset({"/demo/session", "/demo/usage"})
POST = frozenset(
    {
        "/demo/access",
        "/demo/query",
        "/demo/conversation/reset",
        "/demo/logout",
        "/demo/consent?grant=true",
        "/demo/consent?grant=false",
    }
)
REQUEST_HEADERS = (
    "Origin",
    "X-EKA-Demo",
    "X-EKA-Access",
    "X-EKA-Profile",
    "X-EKA-Processing-Scope",
    "X-EKA-Follow-Up",
    "X-EKA-Conversation",
    "Cookie",
)
RESPONSE_HEADERS = frozenset(
    {
        "cache-control",
        "content-security-policy",
        "content-type",
        "link",
        "referrer-policy",
        "retry-after",
        "set-cookie",
        "www-authenticate",
        "x-content-type-options",
        "x-request-id",
    }
)
# Read an HTTP reply over the same Unix-socket bridge used by the historical relay.
GUEST_BRIDGE = """
import socket, sys
with socket.socket(socket.AF_UNIX) as bridge:
    bridge.settimeout(float(sys.argv[2]))
    bridge.connect(sys.argv[1])
    bridge.sendall(sys.stdin.buffer.read())
    reply = bridge.makefile("rb").read(int(sys.argv[3]) + 1)
    if len(reply) > int(sys.argv[3]):
        raise SystemExit("Reply exceeded relay bound")
    sys.stdout.buffer.write(reply)
"""


class BridgeReply(io.BytesIO):
    def makefile(self, *_args):
        return self


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        if self.headers.get_all("Host") != [AUTHORITY]:
            self.send_error(403)
            return
        post = self.command == "POST"
        if post:
            allowed = self.path in POST and self.headers.get_all("Origin") == [ORIGIN]
        else:
            allowed = self.path in PUBLIC_GET | BROWSER_GET or re.fullmatch(
                r"/demo/evidence/[0-9a-f]{64}", self.path
            )
        if not allowed or (
            self.path not in PUBLIC_GET and self.headers.get_all("X-EKA-Demo") != ["browser"]
        ):
            self.send_error(403)
            return

        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Transfer-Encoding")
            or self.headers.get_all("Expect")
            or (lengths and (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0])))
        ):
            self.send_error(400)
            return
        length = int(lengths[0]) if lengths else 0
        query = self.path == "/demo/query"
        if length > BODY_LIMIT:
            self.send_error(413)
            return
        if query and (not length or self.headers.get_all("Content-Type") != ["application/json"]):
            self.send_error(400)
            return
        if not query and length:
            self.send_error(400)
            return

        lines = [
            f"{self.command} {self.path} HTTP/1.1",
            f"Host: {AUTHORITY}",
            "Connection: close",
            f"Content-Length: {length}",
        ]
        if query:
            lines.append("Content-Type: application/json")
        for name in REQUEST_HEADERS:
            values = self.headers.get_all(name, [])
            if len(values) > 1 or any(
                not value.isascii() or not value.isprintable() for value in values
            ):
                self.send_error(400)
                return
            lines.extend(f"{name}: {value}" for value in values)

        try:
            body = self.rfile.read(length)
        except TimeoutError:
            self.send_error(408)
            return
        if len(body) != length:
            self.send_error(400)
            return

        # Only the engineering launcher can select the longer relay window.
        timeout = (34 if self.server.product_recovery else 19) if query else 8
        wire = ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body
        try:
            raw = self.server.exchange(wire, timeout)
            with HTTPResponse(BridgeReply(raw)) as response:
                response.begin()
                payload = response.read(REPLY_LIMIT + 1)
                if len(payload) > REPLY_LIMIT:
                    raise ValueError("Reply exceeded relay bound")
                status = response.status
                headers = [
                    (name, value)
                    for name, value in response.getheaders()
                    if name.lower() in RESPONSE_HEADERS
                ]
        except subprocess.TimeoutExpired:
            self.send_error(504)
            return
        except OSError, ValueError, HTTPException, subprocess.SubprocessError:
            self.send_error(502)
            return
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def guest_exchange(sbx, socket_path, wire, timeout):
    command = [
        sbx,
        "exec",
        "-i",
        "eka-dev",
        "env",
        "-i",
        "PATH=/usr/bin:/bin",
        "/usr/bin/python3",
        "-c",
        GUEST_BRIDGE,
        str(socket_path),
        str(timeout),
        str(REPLY_LIMIT),
    ]
    host_env = {
        key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "USER") if key in os.environ
    }
    return subprocess.run(
        command, input=wire, capture_output=True, timeout=timeout + 2, check=True, env=host_env
    ).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guest_socket", type=Path)
    parser.add_argument("--product-recovery", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"/tmp/eka-vertex-owner\.[A-Za-z0-9]{8}/ui\.sock", str(args.guest_socket)):
        parser.error("Use the owner-only guest socket created for this activation")
    sbx = shutil.which("sbx")
    if sbx is None:
        parser.error("Run this relay from Mac Terminal with the existing sbx CLI")
    with ThreadingHTTPServer((HOST, PORT), RelayHandler) as server:
        server.product_recovery = args.product_recovery
        server.exchange = lambda wire, timeout: guest_exchange(
            sbx, args.guest_socket, wire, timeout
        )
        print(f"Private EKA relay ready at {ORIGIN}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
