# Recorded browser demo

**[Open the published synthetic replay](https://jonnohuang.github.io/enterprise-knowledge-assistant/).** The published site uses the earlier fictional device scenario and illustrates role changes.

## Preview this candidate locally

From the checkout, use the [pinned toolchain](../QUALITY-GATES.md#toolchain-setup).

```sh
uv run --locked --no-dev python -m scripts.build_preview
uv run --locked --no-dev python -m http.server 8001 --bind 127.0.0.1 --directory var/portfolio-replay
```

Open [the local candidate replay](http://127.0.0.1:8001/). Choose a scenario, select a question and open a citation. Try the last question in each scenario for an abstention. The page labels itself **Recorded replay** and serves the checked-in [public fixture](../preview/replay-v2.json). It makes no inference or backend API calls. For the live role and evidence-access check use the [offline Quick Start](../README.md#quick-start).

To refresh the fixture after a reviewed offline change, build with `--capture`. Capture runs the offline SQLite and answer path with a temporary database as the support agent. It omits the access exercise, private excerpts and live request and evidence identifiers. The existing [synthetic fixture](../preview/replay-v1.json) is retained for compatibility checks.

Review a fresh output directory before any future publication. It should contain HTML, CSS, JavaScript, the recorded JSON, data notices and `.nojekyll`. Cite the [data notices](../src/eka/portfolio_data/data-notices.txt) alongside the replay. The candidate preview is prepared for review under a project subpath.
