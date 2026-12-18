# Vertex migration preflight and host launch

The authorized `eka-dev` customer worktree and GitHub branch matched base `6e2042199d6d54bdaa248a97da60f1c7cc4cdcbd`. Both source index hashes and their input manifests matched. GitLab has 3,677 inputs and Wix has 470. The migration uses the exact stored approved text and sends one document per Vertex request. It replaces vectors in copies of the historical SQLite indexes after all attempts settle and every result is complete. Corpus and index identifiers and citation ranges are preserved. The application now requires pinned Vertex provenance and a pinned activation grant before opening the paid route. Both pins remain unset. [Owner amendment](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7832543330)

The exact wire preflight reserved 4,098,157 input tokens, including framing allowance, with a largest per-request reservation of 1,738. At the existing 300 nano-USD per token planning rate this is USD 1.229447100. USD 3 permits at most 732 nano-USD per token with this reserve. The paid command requires the actual verified conservative tariff and its reference. Eight seconds per request plus four seconds pacing gives a serial bound of 13h 49m 24s before local overhead, within a fixed, nonrenewing 15-hour lease. Actual project quota rejection halts the job and preserves the recorded attempt and hold.

Shared settled and held accounting was USD 2.881715550, including USD 2.361423925 outstanding. Cumulative headroom under the revised USD 10 limit is USD 7.118284450. No new attempts or spend were recorded. Up to 4,147 migration attempts and eight owner attempts remain unused. The migration reserves USD 1 of cumulative headroom for owner testing and enforces the USD 3 migration ceiling separately. The earlier Linux Readiness browser step failed at the frozen base and was outside these migration checks.

## Host launch

The approved renewable injection must start the worker. The remote shell has no `sbx` and did not receive the `EKA_VERTEX_ACCESS_TOKEN` placeholder. Execution exited before reserving or sending an attempt. The five focused Vertex contract checks passed. The supplied owner evidence covers the Cloud project and agreement; the live handle still has to be injected through the existing host route.

Run the following in the existing host terminal after setting `VERTEX_RATE_NANO_USD` and `VERTEX_TARIFF_REFERENCE` from the verified Vertex tariff. The verified conservative rate must fit the migration bound. The command uses the existing remote customer worktree, dependency environment and source assets. Keep the placeholder in the launch shell and use the existing proxy mechanism.

```sh
: "${VERTEX_RATE_NANO_USD:?Set the conservative verified Vertex input token rate}"
: "${VERTEX_TARIFF_REFERENCE:?Set the verified Vertex tariff reference}"
handle="$(sbx secret ls --sandbox eka-dev --env-name EKA_VERTEX_ACCESS_TOKEN --quiet)"
test -n "$handle" || exit 1
sbx exec --env "EKA_VERTEX_ACCESS_TOKEN=$handle" eka-dev \
  env PYTHONPATH=/home/agent/.codex/worktrees/eka-4-customer-framework/enterprise-knowledge-assistant \
  /tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python -P -B -m src.eka.vertex_index_migration \
  /Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-r3 \
  /Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-hosted \
  --output /Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-vertex-7832543330 \
  --rate-nano-usd "$VERTEX_RATE_NANO_USD" --tariff-reference "$VERTEX_TARIFF_REFERENCE" --execute
unset handle
```

Use Ctrl-C for an attended stop or SIGTERM to the identified migration worker. A clean stop between attempts can resume using the identical command and unexpired lease. A previously attempted chunk with no vector blocks resume and retains its hold. Never reset ledger rows or send the same chunk again under this authority. The complete worker emits the output path and provenance digest. The 60-minute owner lease starts only after complete provenance, an approved exact live grant and a verified private authenticated browser route. No active URL or live worker exists in this handoff.

## Consolidated licensing and activation status

[EAEP's consolidated decision](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7832747758) governs this continuation. Browser and authorized bearer citation reopens carry the source identity, attribution and license references. GitLab citations show source revision and modifications, with CC BY-SA 4.0 applied to covered shared adaptations. WixQA publisher attribution and the full MIT notice are accessible from About and licenses. The browser presents the independent-demo disclaimer and names the configured live provider in the licensing notice. Complete Vertex index releases include the notices and their checksum in the same-backend provenance manifest.

Nine focused Vertex, HTTP v1 and portfolio tests passed, including notices tamper rejection. Ruff, JavaScript syntax and Git whitespace checks passed. The standalone preview reproduced byte-for-byte from the existing renderer and replay fixture. The historical indexes, migration inputs, replay fixture and dependency lock were preserved. No live validation or additional evaluation ran.

The read-only shared ledger showed USD 0.520291625 settled and USD 2.361423925 retained holds, for USD 2.881715550 accounted and USD 7.118284450 cumulative headroom. The migration scope and result tables were absent. This continuation added zero paid attempts and zero spend. All 4,147 migration attempts and eight owner attempts remain available within their separate ceilings. USD 1.229447100 is the reservation at the planning rate. The public Google Cloud pricing lookup returned HTTP 403 under sandbox network policy, so the tariff was not verified here.

The Remote process ran in `eka-dev` without the host `sbx` CLI or renewable placeholder. The existing host launch above is the next executable step once the tariff is verified through the host route. The migration output and owner listener were absent. The activation pins remain unset and the 60-minute owner lease has not started.

After migration publication and verification of the exact live scope and private route, launch the native server in `eka-dev` through the existing renewable injection with the pinned worktree on `PYTHONPATH` as above. Use the existing authenticated owner state and scoped token. The browser command is:

```sh
/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python -P -B -m src.eka.demo serve \
  --host 127.0.0.1 --port 18971 --framework-surface browser \
  --framework-recording-state "$eka_approved_live_admission_state" \
  --framework-profiles "$eka_locked_release" \
  --framework-gemini-indexes "$eka_completed_vertex_indexes" \
  --framework-vertex-scope "$eka_approved_vertex_scope"
```

Open http://127.0.0.1:18971/ through the verified approved owner-local route, sign in and grant processing consent for the selected profile. Start the lease when the route is ready for owner participation. The eight attempts cover the original combined GitLab and Wix question set. To stop owner testing, revoke processing consent and stop the identified application process, preserving the ledger. A-05 is required before formal semantic acceptance and release.
