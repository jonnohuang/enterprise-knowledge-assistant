"""Process-scoped browser sessions for explicitly enabled synthetic demos."""

import json
import subprocess
from hmac import compare_digest, digest
from ipaddress import IPv4Address
from secrets import token_bytes, token_urlsafe
from time import time

from fastapi import HTTPException, Request

from .generation import ESCALATION_QUESTION

COOKIE = "eka_demo_session"
LIFETIME = 1800
ROLES = {
    "aster-operator": "Harbor support operator",
    "aster-escalation": "Harbor escalation operator",
    "partner-operator": "Summit partner operator",
}
PORTFOLIO_ROLES = {
    "aster-operator": "Support agent",
    "aster-escalation": "Escalation lead",
    "partner-operator": "Partner support",
}
OFFLINE_SAMPLES = (
    {"label": "Answer with a citation", "question": "What does E42 mean?", "firmware": "2.3"},
    {
        "label": "Abstain when a fact is missing",
        "question": "What is the warranty?",
        "firmware": "2.3",
    },
    {
        "label": "Try an escalation-only question",
        "question": ESCALATION_QUESTION,
        "firmware": "2.3",
    },
)


class DemoSessions:
    def __init__(self, default: str, *, offline: bool, portfolio: bool = False):
        self.key = token_bytes(32)
        self.default = default
        self.roles = (
            (PORTFOLIO_ROLES if portfolio else ROLES) if offline else {default: ROLES[default]}
        )

    def _signature(self, fields: str) -> str:
        return digest(self.key, fields.encode(), "sha256").hex()

    def issue(self, role: str) -> str:
        if role not in self.roles:
            raise HTTPException(403)
        fields = f"{role}.{int(time()) + LIFETIME}.{token_urlsafe(12)}"
        return f"{fields}.{self._signature(fields)}"

    def identity(self, request: Request) -> str | None:
        raw = request.cookies.get(COOKIE, "")
        if not raw.isascii() or len(raw) > 160:
            return None
        fields, _, signature = raw.rpartition(".")
        role, _, expiry_and_nonce = fields.partition(".")
        expiry, _, _ = expiry_and_nonce.partition(".")
        if (
            role in self.roles
            and expiry.isdecimal()
            and int(expiry) > time()
            and compare_digest(signature, self._signature(fields))
        ):
            return role
        return None

    def describe(self, role):
        return {
            "role": role,
            "roles": [{"id": key, "label": label} for key, label in self.roles.items()],
        }


def require_browser(request: Request):
    # A custom header blocks form submissions and cross-origin simple requests.
    if request.headers.getlist("x-eka-demo") != ["browser"]:
        raise HTTPException(403)
    if request.method == "POST":
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if request.headers.getlist("origin") != [origin]:
            raise HTTPException(403)


def sandbox_forward_peer() -> str:
    route = subprocess.run(
        ["ip", "-j", "-4", "route", "show", "default", "dev", "eth0"],
        check=True,
        capture_output=True,
        text=True,
    )
    gateways = {entry["gateway"] for entry in json.loads(route.stdout) if "gateway" in entry}
    if len(gateways) != 1:
        raise ValueError("Could not identify the sandbox's IPv4 forwarding peer on eth0.")
    return str(IPv4Address(gateways.pop()))
