"""Package a recorded browser demo for static hosting."""

import argparse
import json
import shutil
from base64 import b64encode
from dataclasses import asdict
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from src.eka.embeddings import OfflineEmbedding
from src.eka.generation import OfflineGeneration
from src.eka.ingest import digest
from src.eka.portfolio_demo import (
    CORPUS,
    PORTFOLIO_TOP_K,
    PortfolioGuide,
    execution_profile,
    generate_passages,
    prepare_portfolio,
)
from src.eka.query import QueryService
from src.eka.retrieval import VectorStore

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "preview"
UI = ROOT / "src" / "eka" / "ui"
FIXTURE = PREVIEW / "replay-v3.json"
STANDALONE = PREVIEW / "interactive-recorded-demo.html"


def capture():
    """Capture normal offline results under the public demo's support role."""
    guide = PortfolioGuide()
    with TemporaryDirectory() as work:
        database = Path(work) / "preview.db"
        prepare_portfolio(database)
        with VectorStore(database, read_only=True) as store:
            service = QueryService(
                store, OfflineEmbedding(), OfflineGeneration(), top_k=PORTFOLIO_TOP_K
            )
            results = {}
            for scenario in guide.scenarios:
                scenario["questions"] = [
                    item for item in scenario["questions"] if item["kind"] != "Access check"
                ]
                for sample in scenario["questions"]:
                    question = sample["question"]
                    raw = service.query(
                        "aster-operator", question, grounded_generation=generate_passages
                    )
                    answer = asdict(raw)
                    del answer["request_id"]
                    # Stable replay IDs, independent of the temporary database namespace.
                    ids = {}
                    for item in answer["evidence"]:
                        old = item["evidence_id"]
                        ids[old] = key = digest(
                            [
                                "portfolio-replay-v3",
                                item["version_id"],
                                item["start_line"],
                                item["end_line"],
                            ]
                        )
                        item.update(evidence_id=key, url="#source")
                    for claim in answer["claims"]:
                        claim["evidence_ids"] = [ids[key] for key in claim["evidence_ids"]]
                    results[question] = answer
    return {
        "version": 3,
        "execution": execution_profile(OfflineEmbedding()),
        "scenarios": guide.scenarios,
        "results": results,
    }


def build(destination, *, legacy=False):
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("ui.css", "ui.js"):
        shutil.copyfile(UI / name, destination / name)
    shutil.copyfile(PREVIEW / "replay.js", destination / "replay.js")
    fixture = PREVIEW / "replay-v1.json" if legacy else FIXTURE
    shutil.copyfile(fixture, destination / "replay.json")
    if not legacy:
        shutil.copyfile(CORPUS / "data-notices.txt", destination / "data-notices.txt")
    html = (
        (UI / "index.html")
        .read_text(encoding="utf-8")
        .replace('href="/ui.css"', 'href="ui.css"')
        .replace(
            '<script src="/ui.js" defer></script>',
            '<meta http-equiv="Content-Security-Policy" '
            "content=\"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'\">\n"
            '  <script src="replay.js" defer></script>\n  <script src="ui.js" defer></script>',
        )
    )
    (destination / "index.html").write_text(html, encoding="utf-8")
    (destination / ".nojekyll").touch()


def standalone_html():
    """Package the same renderer for direct file opening with a hash-only CSP."""
    css = (UI / "ui.css").read_text(encoding="utf-8")
    fixture = FIXTURE.read_text(encoding="utf-8").replace("<", "\\u003c")
    replay = f"window.ekaRecordedFixture = {fixture};\n" + (PREVIEW / "replay.js").read_text(
        encoding="utf-8"
    )
    script = (UI / "ui.js").read_text(encoding="utf-8")
    notices = escape((CORPUS / "data-notices.txt").read_text(encoding="utf-8"))

    def source_hash(value):
        return "'sha256-" + b64encode(sha256(value.encode()).digest()).decode("ascii") + "'"

    csp = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src {source_hash(css)}; script-src {source_hash(replay)} {source_hash(script)}"
    )
    return (
        (UI / "index.html")
        .read_text(encoding="utf-8")
        .replace(
            '<link rel="stylesheet" href="/ui.css">\n  <script src="/ui.js" defer></script>',
            f'<meta http-equiv="Content-Security-Policy" content="{csp}">\n  <style>{css}</style>',
        )
        .replace(
            'href="data-notices.txt" target="_blank" rel="noopener noreferrer"',
            'href="#source-terms"',
        )
        .replace(
            "  </main>",
            '    <details id="source-terms"><summary>Source terms and attribution</summary>'
            f"<pre>{notices}</pre></details>\n  </main>",
        )
        .replace("</body>", f"<script>{replay}</script>\n<script>{script}</script>\n</body>")
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "var" / "portfolio-replay")
    parser.add_argument("--capture", action="store_true", help="Refresh the portfolio replay.")
    parser.add_argument("--standalone", type=Path, help="Write the portable HTML candidate.")
    args = parser.parse_args()
    if args.capture:
        FIXTURE.write_text(
            json.dumps(capture(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    build(args.output)
    if args.standalone:
        args.standalone.write_bytes(standalone_html().encode("utf-8"))
    print(args.output)


if __name__ == "__main__":
    main()
