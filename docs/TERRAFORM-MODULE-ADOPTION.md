# Scan a Terraform module

This guide is for a repository that publishes a Terraform module: a root module, and perhaps `modules/` and
`examples/` folders. At the end, GitHub scans each pull request and each push to the default branch with
Trivy, Checkov and TFLint, and a new CRITICAL or HIGH finding stops the merge.

Before you start, you need:

- a module repository without a scan. To replace a scan that you already have, use
  [Migrate an existing scan](CONSUMER-MIGRATION.md);
- administrator access to the repository, for the last step;
- the [GitHub CLI](https://cli.github.com/) (`gh`) and `jq`, for the full list of findings;
- code scanning in the repository, if you want the results there. Without it, set `upload-sarif: false`. The scan and its
  result still work.

If the repository also holds application code, add the second workflow file from
[Scan application code](APP-CODE-SCANNING.md). [The Terraform example](../examples/terraform-repo/) shows
finished files.

The examples use release `v3.2.0`, the current one. <!-- x-release-please-version -->

## Which folders are scanned

The example in this guide has these files:

```text
.
├── main.tf
├── variables.tf
├── outputs.tf
├── versions.tf
├── modules/
│   └── network/
│       └── main.tf
└── examples/
    └── basic/
        └── main.tf
```

With `terraform-directory: "."`, the scanners do not all read the same folders:

| Scanner | What it reads |
|---|---|
| Trivy | The whole tree, without `.terraform`, `node_modules` and `.git` |
| Checkov | The whole tree, without every path that contains `examples` or `tests`. It does not download modules from outside the repository |
| TFLint | Each of `.`, `modules/network` and `examples/basic`, one after the other |

So `examples/basic` gets Trivy and TFLint, but not Checkov. The setting is `skip-path` in
`configs/<cloud>/.checkov.yaml` of the platform, and Checkov reads each entry as a regular expression.

## 1. Choose the cloud

Set `cloud-provider` to `aws`, `azure` or `gcp`. It decides the settings of Checkov and TFLint. If the module
is for more than one cloud, add one workflow file for each cloud, and let only one of them upload results: see
[Settings for each cloud](MULTI-CLOUD.md#3-add-one-workflow-file-for-each-cloud).

## 2. Find the commit of the release

Call `agenticcodingops/auto-code-scanning` directly. You do not need a copy. Print the full SHA of the newest release with
the commands in [Make the check required, step 3](CI-ONLY.md#3-pin-the-exact-commit). You use this SHA
two times in the next step. If your organisation needs a
fork or a mirror, see [Use a fork or a mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).

## 3. Add the workflow file

On a new branch, add `.github/workflows/terraform-scan.yml`:

```yaml
name: Terraform Security Scan

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  terraform-scan:
    # The called workflow cannot raise these; it needs all four.
    permissions:
      contents: read
      actions: read
      security-events: write
      pull-requests: write
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.2.0 # x-release-please-version
    with:
      terraform-directory: "."
      cloud-provider: "azure"
      scanning-repo-ref: "v3.2.0" # x-release-please-version
```

- Replace both `v3.2.0` values with the full SHA from step 2, and keep the tag as a <!-- x-release-please-version -->
  comment. Set your own branch name and `cloud-provider`.
- Keep `uses:` and `scanning-repo-ref` on the same commit. Without the second one, the scan uses the settings of the
  release that `uses:` names. Releases before 2.3.4 use `v1.0.0` there, which is not a tag, so a file that pins one of
  them must set it.
- Do not add a `concurrency` group with the name `${{ github.workflow }}-${{ github.ref }}`.
  The shared workflow already uses that name.
- You can delete the comments that name `x-release-please`. They only keep this page current.
- For Snyk, add `enable-snyk: true` under `with:`, and pass `SNYK_TOKEN` under a
  `secrets:` key of the same job.

[Workflow inputs and outputs](REUSABLE-WORKFLOWS.md#permissions-to-grant-on-the-calling-job) explains the four permissions.

## 4. Open a pull request and read the result

Push the branch and open a pull request. The scan writes a comment with the title "Security Scan
Results" and up to 20 findings. For the full list, download the result. GitHub keeps the `aggregated-results` file for one day.

```bash
# The runs of the commit you pushed. Copy the databaseId of your scan workflow's newest run.
gh run list --event pull_request --commit "$(git rev-parse HEAD)" \
  --json databaseId,workflowName,createdAt,status
gh run watch <run-id>
gh run download <run-id> --name aggregated-results --dir first
# One line per open finding: severity, tool, rule, file, resource, first line, last line, fingerprint
jq -r '.findings[] | select((.suppressed or .baseline) | not)
       | [.severity, .tool, .rule_id, .file, (.resource // ""), (.line // 0), (.end_line // .line // 0), (.fingerprint // "")] | @tsv' first/aggregated.json \
  | LC_ALL=C sort > first.tsv
```

The download also works when findings made the check fail. If there is no
`aggregated-results` file, the scan stopped before it had a result. Read the log of the failed
job with `gh run view <run-id> --log-failed`.

## 5. Decide about each finding

The Aggregate Results job fails while a CRITICAL or HIGH finding is left, unless you set `fail-on-findings: false`.
Do not merge before each of these findings has a decision: correct it, add it to the baseline, or record an exception.
[Handle a false positive](FALSE-POSITIVES.md) has the steps. Write the decisions in the pull request, and
let a second person review them.

## 6. Merge the pull request

After the merge, the scan also runs on the default branch.

If you use code scanning, open the run and check that each result is there: `trivy-iac`, `trivy-secrets` and `checkov`. The
fourth, Snyk, uploads only with `enable-snyk: true`. A green upload check can still have skipped a file that was missing.

## 7. Require the scan before merging

An administrator adds these five jobs as required checks, in the branch protection rule or the ruleset of the default branch:

- Setup Scanning Tools
- Trivy IaC Scan
- Checkov Policy Scan
- TFLint Scan
- Aggregate Results

On the pull request, the name of your job comes first, for example `terraform-scan / Aggregate Results`. Use the
names on the Checks tab. Require all five, because Aggregate Results
also runs when a scan job fails.

A failed upload fails the separate Upload SARIF job. If a missing upload must stop a merge, require that check too, and keep
`allow-sarif-upload-errors: false`. The five checks above do not prove that the results arrived.

To see that it works, open a test pull request with a finding, as in
[Make the check required, step 4](CI-ONLY.md#4-merge-then-require-the-check).

## Remove the scan

1. Remove the five jobs from the required checks first. Otherwise each open pull
   request waits for checks that never run.
2. Delete `.github/workflows/terraform-scan.yml` in a pull request and merge it.
3. If you want, dismiss or delete the alerts of the scan in code scanning.

## Next step

[Look after the set-up](consumer-repo-setup-guide.md) says what to check regularly.
