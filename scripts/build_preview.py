"""Package the versioned offline replay for review or capture fresh synthetic outputs."""

import argparse
import json
import shutil
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from src.eka.demo_session import OFFLINE_SAMPLES, ROLES
from src.eka.embeddings import OfflineEmbedding
from src.eka.generation import OfflineGeneration
from src.eka.query import QueryService
from src.eka.retrieval import VectorStore

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "preview"
UI = ROOT / "src" / "eka" / "ui"


def capture():
    embedding = OfflineEmbedding()
    with TemporaryDirectory() as work, VectorStore(Path(work) / "preview.db") as store:
        generation = store.publish(ROOT / "data" / "synthetic" / "ag-100", expected_generation=0)
        store.build_index(embedding, expected_generation=generation)
        query = QueryService(store, embedding, OfflineGeneration())
        results = {}
        for role in ROLES:
            results[role] = []
            for sample in OFFLINE_SAMPLES:
                answer = asdict(query.query(role, sample["question"], firmware=sample["firmware"]))
                # Browser replay has no request correlation or runtime session data.
                del answer["request_id"]
                results[role].append(answer)
    return {
        "version": 1,
        "default_role": "aster-operator",
        "roles": [{"id": key, "label": label} for key, label in ROLES.items()],
        "samples": OFFLINE_SAMPLES,
        "results": results,
    }


def build(destination):
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("ui.css", "ui.js"):
        shutil.copyfile(UI / name, destination / name)
    for name in ("replay-v1.json", "replay.js"):
        shutil.copyfile(PREVIEW / name, destination / name)
    html = (
        (UI / "index.html")
        .read_text(encoding="utf-8")
        .replace('href="/ui.css"', 'href="ui.css"')
        .replace(
            '<script src="/ui.js" defer></script>',
            '<meta http-equiv="Content-Security-Policy" '
            "content=\"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'\">\n"
            '  <script src="replay.js" defer></script>\n  <script src="ui.js" defer></script>',
        )
        .replace(
            "<h1>Evidence desk</h1>",
            "<h1>Evidence desk</h1>\n"
            "      <p><strong>Static replay</strong> of synthetic offline results. "
            "Roles illustrate access rules. All replay data is public. No backend or LLM runs here.</p>",
        )
    )
    (destination / "index.html").write_text(html, encoding="utf-8")
    (destination / ".nojekyll").touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "var" / "pages-preview")
    parser.add_argument("--capture", action="store_true", help="Refresh the checked-in replay.")
    args = parser.parse_args()
    if args.capture:
        (PREVIEW / "replay-v1.json").write_text(
            json.dumps(capture(), indent=2) + "\n", encoding="utf-8"
        )
    build(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
