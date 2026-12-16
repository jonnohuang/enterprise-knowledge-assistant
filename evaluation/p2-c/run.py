"""Exercise the private browser routes and save local review evidence."""

import argparse
import http.client
import json
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parent
UNSUPPORTED = (
    {
        "id": "N01",
        "profile": "employee-knowledge",
        "question": "Has my reimbursement already been paid?",
    },
    {"id": "N02", "profile": "wix-support", "question": "What is the current weather in Tokyo?"},
)
DISCLOSURES = {
    "anthropic": "eka-p2c-anthropic-public-and-synthetic-v1",
    "gemini": "eka-p2c-gemini-paid-public-and-synthetic-v1",
}


def cases(cohort):
    if cohort == "owner":
        return json.loads((ROOT / "owner-cases.json").read_bytes())
    if cohort == "unfamiliar":
        rows = json.loads((ROOT.parent / "framework-p2-b2/unfamiliar.json").read_bytes())
        return [{**row, "profile": row["collection"]} for row in rows]
    return UNSUPPORTED


def request(
    port, method, route, *, cookie=None, profile=None, token=None, question=None, consent=None
):
    headers = {"X-EKA-Demo": "browser", "Origin": f"http://127.0.0.1:{port}"}
    if token is not None:
        headers["X-EKA-Access"] = token
    if profile is not None:
        headers["X-EKA-Profile"] = profile
    if cookie is not None:
        headers["Cookie"] = cookie
    body = None
    if question is not None:
        headers.update({"X-EKA-Inference-Consent": consent, "Content-Type": "application/json"})
        body = json.dumps({"question": question})
    with_connection = http.client.HTTPConnection("127.0.0.1", port, timeout=182)
    try:
        with_connection.request(method, route, body=body, headers=headers)
        response = with_connection.getresponse()
        return response.status, response.getheader("Set-Cookie"), json.loads(response.read())
    finally:
        with_connection.close()


def run(args):
    token = args.token_file.read_text().strip()
    with args.output.open("x") as stream:
        for cohort in args.cohort:
            for case in cases(cohort):
                case_id = case["id"]
                if args.only and case_id not in args.only:
                    continue
                status, session, _ = request(args.port, "POST", "/demo/access", token=token)
                if status != 200 or not session:
                    raise SystemExit(f"Private browser sign-in failed, HTTP {status}")
                cookie = session.partition(";")[0]
                profile = case["profile"]
                start = monotonic()
                status, _, result = request(
                    args.port,
                    "POST",
                    "/demo/query",
                    cookie=cookie,
                    profile=profile,
                    question=case["question"],
                    consent=DISCLOSURES[args.provider],
                )
                elapsed = round(monotonic() - start, 3)
                citations = {}
                for item in result.get("evidence", []):
                    key = item["evidence_id"]
                    code, _, evidence = request(
                        args.port,
                        "GET",
                        f"/demo/evidence/{key}",
                        cookie=cookie,
                        profile=profile,
                    )
                    citations[key] = {
                        "http": code,
                        "match": code == 200
                        and all(
                            item.get(k) == evidence.get(k)
                            for k in ("evidence_id", "document_id", "excerpt")
                        ),
                        "source": evidence,
                    }
                record = {
                    "id": case_id,
                    "status": status,
                    "wall_s": elapsed,
                    "result": result,
                    "citations": citations,
                }
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                print(case_id, status, result.get("outcome"), elapsed, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--cohort", choices=("owner", "unfamiliar", "unsupported"), action="append", required=True
    )
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--provider", choices=tuple(DISCLOSURES), default="anthropic")
    run(parser.parse_args())
