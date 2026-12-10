# Static GitHub Pages preview

From the checkout, package the preview and serve it locally:

```sh
uv run --locked --no-dev python -m scripts.build_preview
uv run --locked --no-dev python -m http.server 8001 --bind 127.0.0.1 --directory var/pages-preview
```

Open [the preview](http://127.0.0.1:8001). Choose a sample question, inspect
the citation, and try the escalation question as a support operator and
as an escalation operator.

The preview uses the normal Evidence Desk renderer and a small static
replay. Its [versioned fixture](../preview/replay-v1.json) was captured by
running EKA's offline retrieval and generation against the included
synthetic corpus. Role behavior is illustrative and every replay response
is public. The site runs without FastAPI, provider calls or an LLM.

## GitHub Pages rollout for review

1. Review the files produced under `var/pages-preview` and the visible
   replay notice. The folder should contain only HTML, CSS, JavaScript,
   the approved synthetic JSON fixture and `.nojekyll`.
2. After approval, publish just those files to the repository's Pages
   source and enable Pages for that source in repository settings.
3. Open the resulting project URL and verify sample selection, evidence
   links, abstentions, and role switching under the project subpath.

This checkpoint configures neither a Pages deploy job nor a public Pages
site. To refresh recorded results for review, run the build command with
`--capture`. Capture uses a temporary synthetic index and excludes request
correlation IDs and browser sessions.
