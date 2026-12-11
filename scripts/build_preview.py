"""Package a recorded browser demo for static hosting."""

import argparse
import json
import shutil
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from src.eka.embeddings import OfflineEmbedding
from src.eka.generation import OfflineGeneration
from src.eka.ingest import digest
from src.eka.portfolio_demo import CORPUS, PORTFOLIO_TOP_K, PortfolioGuide, prepare_portfolio
from src.eka.query import QueryService
from src.eka.retrieval import VectorStore

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "preview"
UI = ROOT / "src" / "eka" / "ui"
FIXTURE = PREVIEW / "replay-v2.json"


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
                        "aster-operator", question, grounded_generation=guide.generate
                    )
                    answer = asdict(raw)
                    del answer["request_id"]
                    # Stable replay IDs, independent of the temporary database namespace.
                    ids = {}
                    for item in answer["evidence"]:
                        old = item["evidence_id"]
                        ids[old] = key = digest(
                            [
                                "portfolio-replay-v2",
                                item["version_id"],
                                item["start_line"],
                                item["end_line"],
                            ]
                        )
                        item.update(evidence_id=key, url="#source")
                    for claim in answer["claims"]:
                        claim["evidence_ids"] = [ids[key] for key in claim["evidence_ids"]]
                    results[question] = answer
    return {"version": 2, "scenarios": guide.scenarios, "results": results}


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "var" / "portfolio-replay")
    parser.add_argument("--capture", action="store_true", help="Refresh the portfolio replay.")
    args = parser.parse_args()
    if args.capture:
        FIXTURE.write_text(
            json.dumps(capture(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    build(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
