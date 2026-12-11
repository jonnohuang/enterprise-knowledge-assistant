# Demo and acceptance guide

## Recruiter demonstration · about 90 seconds

1. **Problem** · A support agent has to sort through help articles, determine which procedure applies and verify it before replying.
2. **Workflow** · Open the interactive recorded demo. In **Customer Support**, choose **Name servers or pointing?**. Read the distinction between Wix-managed DNS and DNS at the current host.
3. **Evidence** · Open both citations. Show where an agent can inspect the exact wording before closing the ticket.
4. **Trust** · Choose **Ask for a downtime guarantee**. EKA leaves the question with the agent when the available documentation cannot establish a guarantee.
5. **Engineering** · The interface records how the answer was produced. The functional path gives retrieval and citations the same authorization boundary.

## Technical interview · about five minutes

Spend a minute on the Wix decision, then open **Enterprise Technical Support** and show **Triage an index failure and verify a search**. Compare the two passages and ask about the missing DataPower metric. Explain that the MySQL guidance is similar in topic but belongs to a different product.

Run the offline app for the role exercise. The two scenarios are categories in a shared fictional tenant. Scenario selection changes the guide in the browser. Server-side signed demo sessions determine scope, and current evidence is checked again when it is opened. These roles model controls for a demonstration. A deployed identity integration needs separate design and review.

Point to the runtime line. Offline uses deterministic passage selection and EKA hash vectors. The replay identifies the offline execution that produced it. The private hosted candidate uses Gemini's reviewed-question path if the documented prerequisites are satisfied. Show a live customer answer only after a verified invocation under the active grant. The earlier synthetic hosted evidence and 7/8 held-out abstention result remain separate. [Hosted evidence](PORTFOLIO-RELEASE-CANDIDATE.md) · [Deployment plan](GCP-DEPLOYMENT.md)

## Customer discovery and pilot

Target agents answering recurring launch and troubleshooting tickets, with a team lead responsible for escalation policy. Confirm which categories require multiple articles, which sources are maintained, how agents verify replies, which roles can see on-call runbooks and which missing facts force a human handoff.

Pilot with a small labeled ticket set and two source reviewers. Measure time to a cited response, complete answers on answerable tickets, abstention on unsupported tickets, citation verification and unauthorized access attempts. Agree thresholds with the team before measuring. Treat any scope violation as a stop. Route missing or contested evidence to a named support owner. These are value hypotheses and acceptance measures for a future pilot.

## Owner acceptance

1. Open the candidate commit on GitHub and review the rendered README. Open the candidate download link, use **Download raw file**, and open the HTML in your browser. Check both scenarios, two citations, the missing-information question, the execution line and source terms.
2. On native macOS, clone the candidate and start the offline app.

   ```sh
   git clone --single-branch --branch codex/eka-4-portfolio-release https://github.com/jonnohuang/enterprise-knowledge-assistant.git
   cd enterprise-knowledge-assistant
   ./scripts/start-demo.sh
   ```

3. Choose **Name servers or pointing?** and open both citations. Choose **Ask for a downtime guarantee** for an abstention. Switch to **Enterprise Technical Support**, choose **Triage an index failure and verify a search**, inspect both citations and then ask about the missing DataPower metric.
4. Under **Access demo**, ask **Route an escalation handoff** as **Support agent**. Switch to **Escalation lead**, repeat the question, open the citation and record its link address. Switch back to **Support agent**. The answer clears. In DevTools on the same app tab, run `fetch('/demo/evidence/<copied ID>', {headers: {'X-EKA-Demo': 'browser'}}).then(response => console.log(response.status))` with the saved ID. Expect 404. Opening the address directly omits the browser header and exercises a different access check.
5. Confirm the live offline runtime shows deterministic passage selection, `eka-hashed-tokens` and SQLite. Stop with `./scripts/stop-demo.sh` and check that the printed URL no longer serves the app.
6. Run the [private customer Gemini procedure](HOSTED-DEVELOPMENT.md#private-customer-gemini-candidate) only when its preflight criteria are met. Check the provider/model line, one two-source question and one unsupported question per scenario. Record the outcome and the updated ledger totals.

Owner acceptance for this refinement remains open. Automated evidence covers Linux desktop Chromium and an emulated mobile viewport. The Windows browser check exercises the standalone file. WSL2 execution and native macOS launch remain owner checks. The visitor time targets guide review and have no external timing study.
