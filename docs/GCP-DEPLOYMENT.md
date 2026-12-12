# Private Cloud Run deployment proposal

Complete local live R2 engineering verification and the owner's product
acceptance before seeking GCP provisioning approval. The bounded local grant
and an authenticated Cloud Run pilot require distinct approvals.
[Local acceptance record](CUSTOMER-LIVE-R2.md)

## Scope for approval

| Component | Proposed resource |
| --- | --- |
| Public demo | GitHub Pages serves the static recorded artifact from the existing Pages source. |
| Functional application | One private Cloud Run service named `eka` in `us-central1`, in a new EKA-only GCP project. Use a unique owner-approved project ID. |
| Image | One regional Artifact Registry Docker repository named `eka`. Deploy a Linux AMD64 image by digest. |
| Knowledge store | Read-only, baked SQLite corpus and vector snapshot per revision. Replacing a document produces a new image and revision. |
| Inference | Deterministic offline provider by default. A possible later private Gemini mode uses the Gemini Developer API and separate ongoing authorization. Cloud Run does not require a move to Vertex AI. |

The first authenticated service would demonstrate reproducible deployment and the functional API to technical interviewers. A public deterministic endpoint adds an abuse and uptime surface and gives a recruiter little beyond the reviewed replay. Start with the replay and the private service.

## Identity and prerequisites

Before provisioning, Cloud Chat should verify the RR-03/RR-04 records and their application to a new EKA project. The EKA repository carries a historical Cloud Run design direction. It contains no authoritative RR-03/RR-04 acceptance or reusable cloud identity grant. Confirm approved project creation and billing linkage, approved operator authentication and audit identity, artifact publication identity, invoker audience, billing ownership and teardown authority. Historical CAF projects, identities and infrastructure are outside this proposal. [Existing design record](SPECIFICATION.md)

- A bootstrap operator with approved project-administration access enables the required APIs and creates identities, the regional registry and budget notifications. After bootstrap, use a deployer scoped to the repository and the service. It needs Artifact Registry Writer on the repository, the Cloud Run permissions required to deploy revisions, and Service Account User on the EKA runtime identity. As IAM is narrowed, preserve an approved owner who can change service access and delete resources.
- Give the runtime a dedicated service account with zero product-level roles in offline mode. Cloud Run's service agent requires repository read access if the image is stored in a different project. Keep artifact, service and runtime identity in the same approved project by default.
- Grant Cloud Run Invoker only to named reviewers or a small approved group. Require IAM authentication and leave unauthenticated invocation disabled. Use no persistent service-account keys. A future live mode would need a separate decision for credential delivery, ledger durability and spend enforcement.

## Build and application boundary

1. On native Linux AMD64, run `sh scripts/build-image.sh eka:offline` and `sh scripts/smoke-image.sh eka:offline` with the pinned Python, uv and lockfile. The build uses hash-pinned base images and a hash-verified wheelhouse with build networking disabled. The image bakes the reviewed portfolio snapshot with the same `prepare_portfolio` path and serves it read-only as UID 10001 from `/opt/eka-data/portfolio.db`. Check that a fresh container is ready with an empty writable filesystem and no startup ingestion or inference.
2. The cloud entry point listens on `0.0.0.0:$PORT` and checks one exact configured service Host. It ignores forwarded headers as authority, keeps API bearer checks, preserves tenant/group authorization and rejects hosted providers. The local demo still requires a direct loopback or approved forwarding peer and a localhost Host header. Use Cloud Run IAM as the edge authentication boundary. Keep the existing local launcher's loopback checks.
3. After registry approval, stage the AMD64 image under the regional registry path, push it using the approved deployer identity, and record the digest returned by Artifact Registry. Use that digest for deployment. For an initial API smoke, use an IAM identity token in `X-Serverless-Authorization` and the EKA demo bearer in `Authorization`. Keep demo browser session issuance off in the initial Cloud Run revision. For browser review, verify the owner-authenticated proxy with the separate application access header. The localhost access demonstration remains the default owner workflow. Provide any per-revision API bearer via approved secret injection and narrowly scoped runtime access to that secret only. The offline service needs no model credential.
4. Run as non-root UID 10001. An immutable SQLite snapshot carries its one version of knowledge, including after restart. The container filesystem is ephemeral. Keep writes, temporary files and any launch state disposable. Durable tickets, source changes, hosted quotas or ledgers require separate design. Request IDs, status, route class, latency and counts are sufficient for operational visibility. Keep prompts, excerpts, provider responses, credentials and request headers out of logs.

## Proposed configuration and verification

The commands below are for the approved deployment change after the ingress and snapshot checks above. Use an approved project, operator identity and private test caller. Start with 1 vCPU, 512 MiB, request-based CPU allocation, zero minimum instances, one maximum instance, concurrency 2 and a 30-second request timeout. The FastAPI offline query deadline remains narrower. Review after seven days and tear down after the interview window.

```sh
# Set these explicitly for the approved EKA project and immutable image.
: "${EKA_GCP_PROJECT:?set the approved EKA project ID}"
: "${EKA_GCP_IMAGE:?set the pushed AMD64 image digest reference}"

gcloud run deploy eka --project "$EKA_GCP_PROJECT" --region us-central1 \
  --image "$EKA_GCP_IMAGE" --no-allow-unauthenticated \
  --service-account "eka-runtime@$EKA_GCP_PROJECT.iam.gserviceaccount.com" \
  --cpu 1 --memory 512Mi --cpu-throttling --min 0 --max 1 \
  --concurrency 2 --timeout 30 --port 8080

EKA_RUN_URL=$(gcloud run services describe eka --project "$EKA_GCP_PROJECT" \
  --region us-central1 --format='value(status.url)')
EKA_ID_TOKEN=$(gcloud auth print-identity-token)
curl --fail-with-body -H "X-Serverless-Authorization: Bearer $EKA_ID_TOKEN" "$EKA_RUN_URL/readyz"
curl --fail-with-body -H "X-Serverless-Authorization: Bearer $EKA_ID_TOKEN" \
  -H "Authorization: Bearer $EKA_DEMO_TOKEN" -H 'Content-Type: application/json' \
  --data '{"question":"Who manages my DNS if I use Wix name servers instead of pointing?"}' \
  "$EKA_RUN_URL/v1/query"
```

Confirm health and readiness, then follow a returned evidence ID under the same authorization. Check that a request without IAM access is rejected, that a request without the EKA bearer is rejected and that a known-false question abstains. Validate normal restart, use of the same image digest after rollback and redaction in Cloud Logging. Keep access tokens and output out of shared shell transcripts. Grant the invoker binding separately only after owner approval. [Cloud Run IAM authentication](https://cloud.google.com/run/docs/authenticating/overview) · [Cloud Run contract](https://cloud.google.com/run/docs/container-contract)

## Cost and risk

Illustrative gross rates for US Tier 1 request-based Cloud Run are $0.000024 per vCPU-second, $0.0000025 per GiB-second and $0.40 per million requests. At 1,000 requests with one active second each, 1 vCPU and 0.5 GiB, the simple gross compute and request estimate is about **$0.026**. Startup and shutdown, billing granularity, instance overlap and actual concurrency affect usage. Additional planning assumptions are 0.7 GB of images at $0.10 per GB-month before allowances, 0.1 GiB of logging at $0.50 per GiB before allowances and 0.1 GB of outbound transfer at an illustrative $0.12 per GB. These illustrative inputs total approximately **$0.16** before allowances. The sandbox returned an approval response on the official pricing pages. Confirm current applicable rates, account tier and egress destination before approval. [Cloud Run pricing](https://cloud.google.com/run/pricing) · [Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing) · [Cloud Logging pricing](https://cloud.google.com/stackdriver/pricing) · [Network pricing](https://cloud.google.com/vpc/network-pricing)

Project billing alerts at thresholds such as $1 actual and $3 forecast are notifications. Cloud Run scaling limits and budgets are not hard spending caps. Limit access, retain only accepted image versions, keep the service ephemeral and review registry, logging and data-transfer usage during the trial. Future Gemini calls require an active approval window, an exact egress policy, an application-owned durable shared ledger with pre-dispatch reservations and a hard application cap. The current local ledger must stay local. Cloud Run's ephemeral disk does not preserve it across revisions or concurrent instances.

## Revision rollback and teardown

Record the accepted image digest and stable revision. Use `gcloud run services update-traffic eka --to-revisions "$EKA_STABLE_REVISION=100"` with the same project and region to restore that revision and repeat the authenticated smoke. Testers should keep using the stable service URL. [Traffic management](https://cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration)

At the end of the authorized demo, revoke invoker permissions and delete the Cloud Run service and any revision tags. Delete Artifact Registry images and the dedicated repository. Remove runtime secrets and their bindings, service accounts and delegated IAM bindings, budget notifications and any dedicated log sinks or retained log buckets. Regional image storage and logs can survive service deletion. Check for unused network resources, optional cloud-build artifacts and residual charges. If the dedicated project is no longer needed, request project deletion through the approved operator and verify billing is closed for that project.

No resources or IAM changes have been made for this proposal.

## R18 implementation and release handoff

The committed [Terraform root](../infra/gcp) pins Terraform 1.17.3 and
Google provider 7.46.2. It prepares the EKA-only project, regional
Artifact Registry, named invokers, workload federation, separate release
and runtime identities, an empty Secret Manager resource and $5 monthly
budget notifications. The default infrastructure stage omits the Cloud
Run service until an approved digest and numbered secret version are
provided. The server packages the offline SQLite snapshot at image build
time, opens it read-only and has a dedicated `serve-cloud` entry point
that accepts only the exact canonical service Host and offline browser
bearer. The local path retains its own peer and Host checks. The cloud
entry point ignores caller-controlled forwarded headers. Sessions and
role selection are unavailable there. Browser requests use
`X-EKA-Access` so a local authenticated proxy can add Google identity
without overwriting the app credential. The v1 API retains its existing
`Authorization` contract.

Direct IAP may remove the CLI proxy step for browser users, but requires
a separate IAP/OAuth and org-routing review, the IAP service identity's
invoker binding and explicit reviewer access. The app does not read
unsigned IAP identity headers. Start with a named reviewer running
`gcloud run services proxy eka --project <approved-project> --region us-central1 --port 8080`.
Open `http://localhost:8080`, enter the approved app access token and use
a guided or typed question. Validate the canonical backend Host,
authentication and origin in the actual owner smoke before publication.

### Exact external release sequence

1. Cloud Chat reviews the immutable candidate, R18 and RR-03/RR-04
   identity prerequisites, the independent $5 infrastructure proposal
   and the bootstrap operator's project, billing and API privileges.
   Ensure the bootstrap quota project has Billing Budgets API access.
   Use an approved private state backend or owner-controlled state
   location. Review Terraform plan before any authorized apply.
2. After owner approval, bootstrap Terraform with no image or secret
   version. Store a new app access token as a numbered Secret Manager
   version through the approved owner channel. Terraform tracks only
   the secret resource and version number. Use no provider secret.
3. Configure a GitHub environment named `eka-cloud-release` restricted
   to the reviewed branch. Add the owner as a required reviewer, clear
   **Prevent self-review** for the single-owner pilot, and disable bypassing
   protection rules. The owner still explicitly approves the pending job
   after dispatch. When a second independent reviewer is available, enable
   **Prevent self-review**. Set `EKA_APPROVED_SHA`, `EKA_GCP_PROJECT`,
   `EKA_WORKLOAD_IDENTITY_PROVIDER` and `EKA_RELEASE_SERVICE_ACCOUNT`
   variables from the reviewed SHA and Terraform outputs. The workload
   provider fences repository ID, workflow, branch, environment and
   manual dispatch. The reviewed GitHub environment is required for
   the approval step. This is direct GitHub Actions delivery over WIF
   rather than a second builder or a service-account key.
4. GitHub requires a `workflow_dispatch` workflow on the repository's
   default branch. The accepted `main` currently has no
   `.github/workflows/cloud-release.yml`. Obtain separate approval to
   promote the reviewed workflow to the default branch before scheduling
   cloud delivery. Leave the release job restricted to the candidate ref.
   Then dispatch **EKA private cloud release** for the exact reviewed SHA
   with deploy off. If a path-filtered check did not run, first dispatch
   the existing container gate for that SHA. The release job verifies
   both workflow successes, builds locally on AMD64, tests the offline
   snapshot and publishes an immutable SHA tag. Capture the reported
   digest.
5. After service approval, apply the reviewed digest and the approved
   numbered secret version to bootstrap the private service. Review
   named invoker bindings and ensure there is no public member. Verify
   the authenticated proxy end to end. Subsequent separately approved
   release dispatches can stage a digest with no traffic. Terraform
   owns service infrastructure and ignores the image field after its
   first revision, so a plan does not replace staged images. Promote
   the reviewed revision only after approval and local image checks. Inspect
   the staged revision's Ready condition. Run the authenticated browser smoke
   on the canonical service URL after the approved traffic change, with the
   stable revision recorded for immediate rollback. Traffic-tag URLs are
   outside the application's canonical Host boundary.
6. For teardown, first remove the environment and CI access, revoke
   invokers and stop traffic. Review separate deletion changes for
   the protected service and project. Remove registry images and
   secret versions, check logs and final billing and use approved
   Terraform/state handling. Publish Pages or merge main only after
   their independent approvals.

Local validation uses `terraform fmt -check`, `terraform init
-backend=false`, `terraform validate`, actionlint and the isolated
`scripts/smoke-cloud-image.sh` HTTP checks. This preparation does not
exercise GCP IAM, WIF, the authenticated proxy, state operations or a
deployed revision. The prior estimate is illustrative and official
pricing still needs owner confirmation.

Propose **up to $5 for the initial seven-day infrastructure pilot**, separately from inference. Keep the monthly budget notification at $5 with earlier thresholds. Review actual use daily and stop early enough to account for delayed billing.

### Owner command checklist after approvals

Use the dedicated authenticated `eka` configuration and owner-controlled
Terraform state. The CLI profile and Terraform Application Default Credentials
are separate. Use the owner-approved Terraform authentication on the Mac. Keep
host credentials out of the sandbox. Prepare a private absolute `EKA_TFVARS` path with the
approved project and billing IDs, the numeric GitHub repository ID, and
named invokers. Keep `bootstrap_image` and `demo_secret_version` null in the
first plan. Confirm the bootstrap identity and quota project can use the
Billing Budgets API.

```sh
terraform -chdir=infra/gcp init -lockfile=readonly
terraform -chdir=infra/gcp plan -var-file="$EKA_TFVARS" -out="$EKA_PLAN"
terraform -chdir=infra/gcp show "$EKA_PLAN"
# Run only after separate provisioning approval of the saved plan.
terraform -chdir=infra/gcp apply "$EKA_PLAN"
terraform -chdir=infra/gcp output -raw workload_identity_provider
terraform -chdir=infra/gcp output -raw release_service_account
```

Provision the numbered `eka-demo-token` version through the private owner
channel and record its number without putting the token in state or shell
history. After the default-branch workflow and protected environment are
approved, verify the candidate ref is at `EKA_APPROVED_SHA`, then queue the
registry-only build and approve the environment job in GitHub.

```sh
gh workflow run cloud-release.yml --ref codex/eka-4-portfolio-release \
  -f commit="$EKA_APPROVED_SHA" -f deploy=false
```

Set `bootstrap_image` in the private variable file to the workflow's exact
image digest and `demo_secret_version` to the approved version. Review a new
saved plan, obtain approval, then apply it. Record the accepted revision and
test both authentication layers. Verify unauthenticated and incorrect-app-token
requests are rejected, then use the proxy and submit one guided and one typed
question. Inspect citations and verify the offline runtime label.

```sh
gcloud --configuration=eka run services proxy eka --project "$EKA_GCP_PROJECT" \
  --region us-central1 --port 8080
# After a failed approved rollout, stop the smoke and restore the accepted revision.
gcloud --configuration=eka run services update-traffic eka --project "$EKA_GCP_PROJECT" \
  --region us-central1 --to-revisions "$EKA_STABLE_REVISION=100"
```

For teardown, block CI and revoke invokers first. Under separate approval,
review a Terraform plan removing the service and project deletion protections
and apply that configuration change. Review a saved destroy plan and confirm
that the dedicated registry, images, identities, secret versions and budget
will be removed. After the approved deletion, check remaining log resources,
the dedicated project's billing linkage, charges and state retention.
