# Interactive recorded demo

## Public browser demo

1. Open the [public recorded demo](https://jonnohuang.github.io/enterprise-knowledge-assistant/).
2. Choose **Customer Support** and **Name servers or pointing?**, then open each citation.
3. Choose **Enterprise Technical Support** and **Investigate a missing DataPower metric**. Expect **No answer**.
4. Check that the banner reads **Interactive recorded demo** and the runtime identifies deterministic passage selection, EKA embeddings and SQLite. Open **Source terms** for attribution.

The site uses the reviewed artifact from candidate `ec63e291906cb817572af78e5da63bdbcd2c95d8`. GitHub Pages reported a successful build of `f666a6dc201c0edd0001bce5a97dbc277898a148` from `gh-pages`. The site has no live provider or backend. For offline viewing, download the [standalone HTML](../preview/interactive-recorded-demo.html).

## Build the release artifact

From the candidate checkout with the [pinned toolchain](../QUALITY-GATES.md#toolchain-setup):

```sh
mkdir -p var/portfolio-package
uv run --locked --no-dev python -m scripts.build_preview \
  --output var/portfolio-package/pages \
  --standalone var/portfolio-package/interactive-recorded-demo.html
cmp preview/interactive-recorded-demo.html var/portfolio-package/interactive-recorded-demo.html
uv run --locked --no-dev python -m http.server 8001 --bind 127.0.0.1 --directory var/portfolio-package
```

Open [the candidate under a project subpath](http://127.0.0.1:8001/pages/). The existing Readiness workflow packages the same files into an artifact named for the candidate SHA after its Linux browser checks. GitHub's workflow artifact download can require a sign-in. The checked-in portable HTML is also downloadable from the public source tree.

The `pages/` package contains HTML, CSS, JavaScript, recorded JSON, source notices and `.nojekyll`. All evidence is public. The capture excludes the group-restricted exercise and live request and evidence IDs. `--capture` refreshes the source fixture using the normal deterministic SQLite path.

## Publication after owner authorization

1. Identify the exact accepted candidate SHA and verified Readiness artifact. Compare the candidate standalone file with the generated copy and review the `pages/` file list.
2. In a separate checkout of the current `gh-pages` branch, copy **only** the contents of the accepted artifact's `pages/` directory. Stage the site diff and remove the prior replay assets from that branch as part of the authorized replacement. Commit and push that site update through the existing Pages source configuration.
3. Confirm GitHub reports the new deployment. Open the [Pages URL](https://jonnohuang.github.io/enterprise-knowledge-assistant/) and check both scenarios, citations, abstention, runtime label, source terms and a narrow viewport under the repository subpath.
4. Keep the candidate README's main link on the published browser URL. Coordinate the source promotion and release tag with Cloud Chat separately. A Pages deployment failure leaves the standalone fallback usable while the published site is repaired.

The preparation job produces an artifact with read-only repository permissions. Publishing the site and publishing the source release are separate owner actions.
