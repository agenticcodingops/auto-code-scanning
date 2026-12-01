# Questions the repository does not answer

The repository leaves these questions unanswered; this list does not supply answers ([roadmap](../ROADMAP.md), [prerequisites cost notes](../PREREQUISITES.md#cost-and-run-time)).

- How many consumer repositories use the project, and which repository types do they contain? The repository supplies examples but no adoption count ([examples](../../examples/)).
- Who uses it outside this repository, and what outcomes have they observed? The repository records no customers, users or case studies ([README](../../README.md)).
- What are the median and tail durations of each local hook on real consumer repositories? The repository gives targets and fixture checks, not field measurements ([performance guide](../PERFORMANCE-OPTIMIZATION.md#performance-targets)).
- What are the median CI minutes and monetary cost per pull request by repository size? The repository explicitly publishes no estimate ([prerequisites](../PREREQUISITES.md#cost-and-run-time)).
- What is the model-token use or monetary cost of a typical fix-loop run? The repository states the billing source and caps, but publishes no estimate ([fix loop](../FIX-LOOP.md#secrets)).
- What percentage of findings are true positives, suppressed, fixed by a person or fixed by the optional loop? The metrics workflow records scan data, but the repository publishes no aggregate outcome dataset ([Terraform workflow metrics job](../../.github/workflows/reusable-scan.yml#L1005)).
- How often does the fix loop succeed, defer to human review or introduce a regression in real pull requests? The repository documents controls but provides no rate ([fix loop](../FIX-LOOP.md#5-operating-the-loop)).
- Which exact operating-system and tool-version combinations were tested for release 3.1.6? The setup guide says its floors are not a claim that every combination was tested ([setup guide](../SETUP-GUIDE.md#1-prerequisites)).
- Why does the prerequisites page say its version table is for release 3.1.2 while the README and quick start name 3.1.6? The page directs readers to the setup guide when versions differ but does not explain the stale label ([prerequisites](../PREREQUISITES.md), [README](../../README.md#pin-a-version)).
- What service-level objective applies to pin freshness, open security fixes or release cadence? The repository defines a weekly report and a release process, but no service-level objective ([pin freshness](../PIN-FRESHNESS.md), [maintainers](../MAINTAINERS.md#release-process)).
- Which roadmap items have committed dates, owners or funding? The roadmap describes directions but does not provide those commitments ([roadmap](../ROADMAP.md)).
- What retention, privacy or compliance rules apply to SARIF, workflow artifacts, PR comments and model-provider data in a consumer organisation? The repository describes technical data flow but sets no consumer policy ([security model](../SECURITY-MODEL.md), [reusable workflows](../REUSABLE-WORKFLOWS.md)).
- What migration evidence exists for large or long-lived consumer repositories? The repository gives a migration procedure but no measured migration reports ([consumer migration](../CONSUMER-MIGRATION.md)).
