# Private owner browser and proposed live smoke

Executable `d87d1e62e5f53052352445e14f9844a1cc3cdcf1` rejects live activation before opening the paid project ledger or reading a provider credential. Owner GUI access is open. The existing eka-dev Wayland socket responds but offers only `wl_seat` and `zwlr_data_control_manager_v1`. It lacks `wl_compositor` and `xdg_wm_base`. Headful Chromium did not open a window. The earlier documented owner listener on port 18805 was absent. The authenticated loopback browser HTTP flow passed with the nonbillable fixture. No public listener, forwarding change, new mount or alternate GUI was introduced.

## Launch requirements

Supply a verified owner-visible browser with access to the same approved private loopback route, then verify sign-in on that route. The final ARM64 image also lacks curl. The existing native eka-dev path has curl and is the candidate for a separately authorized live route with reviewed containment. Verify curl's bounded request and response support and the approved isolated provider egress before activation.

The future launch uses the approved pinned executable with the exact signed live scope and separate, provisioned admission state. Use the existing locked Python environment. Supply the authenticated owner token through the existing local private route. The shell below identifies the candidate command after these requirements are met.

```sh
python -m src.eka.demo serve --host 127.0.0.1 --port 18971 \
  --framework-surface browser \
  --framework-recording-state "$eka_approved_live_admission_state" \
  --framework-profiles "$eka_locked_release" \
  --framework-gemini-indexes "$eka_locked_gemini_indexes" \
  --framework-gemini-scope "$eka_approved_live_scope"
```

On the approved owner browser route open http://127.0.0.1:18971/ and authenticate. Verify the Google Gemini disclosure and remaining provider attempts. Grant consent for the selected profile and reopen a citation from the response. Switch profiles and verify that a new grant is needed. Revoking processing consent must stop further sends and withhold an in-flight response. Current authenticated local evidence remains readable under the same principal and profile authorization.

The live worker lock serializes the approved surfaces and shares one query and stage lease. Stop the browser worker before starting the bearer worker with the same state, `--framework-surface bearer`, and the authorized `--framework-bearer-profile`. The scope admits each exact surface/profile question once. Verify the read-only HTTP v1 citation contract and send requests only through the separately approved route. Stop the process on the first unknown charge, timeout, quota miss, model/version mismatch, unauthorized content or material grounding/applicability/citation failure. Preserve the lease and paid ledger and reconcile the authoritative hold before resuming under new authority.

## Four exact public-development questions

| Surface | Profile | Exact question | Record |
| --- | --- | --- | --- |
| Owner browser | GitLab employee knowledge | I'm expecting a baby. What leave benefits are available to US employees, and how do I apply? | B03 |
| Owner browser | Wix customer support | Has free shipping been applied to my order? | C09 |
| Permitted bearer HTTP v1 | GitLab employee knowledge | What does GitLab sell? | C06 |
| Permitted bearer HTTP v1 | Wix customer support | What is Wix? | C10 |

One proposed 60-minute lease covers these four requests, at most eight paid reservations and starts across both surfaces, with one embedding and one generation per eligible query, zero retries and zero extra provider probes. Select `gemini-3.1-flash-lite` with its exact approved response version and `gemini-embedding-001`, 768 dimensions, with the existing `customer-demo-r1` indexes. Keep the 15-second application deadline, 8-second embedding and 14-second generation bounds, 12,288-byte wire ceiling and 800 visible output tokens. Preserve first attempts, model/version and usage observations, stage start, holds, source reopens and owner feedback. [Public owner cases](../p2-c/owner-cases.json) · [B03 source](../framework-p2-b1/cases.md)

## Conditional exposure calculation

The December 17 engineering illustration uses the existing planning rates of 300 nano-USD per embedding input token, 500 per generation input token and 3,000 per billed output token. It uses a conservative illustration of 65,536 billed output tokens plus the 800 visible-token ceiling. These values are planning inputs pending verification of the actual dated tariff and the paid ledger's billed model limit. At 12,288 wire bytes plus the 256-token reserve allowance, the maximum priced illustration is:

```text
Embedding        12,544 × 300                      =   3,763,200 nano-USD
Generation       12,544 × 500 + 66,336 × 3,000      = 205,280,000 nano-USD
Four pairs       4 × 209,043,200                    = 836,172,800 nano-USD
Remainder under proposed incremental USD 1         = 163,827,200 nano-USD
Required project headroom at those rates           = 836,172,800 nano-USD
```

Use the actual verified tariff, billed output limit and all billed thinking usage when freezing the scope. The existing project cap remains at most USD 5. Under the illustration, cumulative accounted spend and unresolved holds must be no greater than USD 4.1638272 for four pairs to fit the full project cap. The increment also has a separate lease cap. The current ledger balance, unresolved liabilities, dated tariff and exact model billable limit were outside the offline engineering scope and remain unverified. Publish the signed grant and registered ledger reference only after the owner and EAEP separately authorize dispatch and the required material security, rights, retention and A-05 gates are satisfied. [Existing Gemini pricing reference](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)
