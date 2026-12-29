# Workflow inputs and outputs

This page lists every input, output, secret and permission of the shared workflows. Use it when you write or review a workflow file
of your own. To add your first scan, start with [Add one file](../README.md).

The current release is `v3.1.7`. <!-- x-release-please-version -->

Your workflow file calls a shared workflow with `uses:`. The files of the shared workflows are in `.github/workflows/` of this
platform.

## Choose a workflow

| Workflow | What it does | File to copy |
|---|---|---|
| `reusable-scan.yml` | Scans Terraform with Trivy (settings and secrets), Checkov, TFLint and, if you want, Snyk IaC. CRITICAL and HIGH findings fail it. It uploads the results to code scanning and comments on the pull request | `templates/workflows/terraform-scan.yml` |
| `code-security-scan.yml` | Scans C#, TypeScript and JavaScript with Semgrep, and all files for secrets with Trivy. It uploads the results to code scanning | `templates/workflows/code-security-scan.yml` |
| `autonomous-fix.yml` | The fix loop. It proposes a small fix on a pull request that you chose, builds it, checks it and pushes it | `templates/fix-loop/autonomous-fix.yml` |
| `pin-freshness.yml` | Reports pinned versions that have a newer version, in one issue | [Example](PIN-FRESHNESS.md#call-from-another-repository) |

[Scan a Terraform module](TERRAFORM-MODULE-ADOPTION.md) has a complete Terraform file, and [examples](../examples/) has complete repositories.

## Rules for every call

### Pin the version

- Pin `uses:` to the full commit SHA of a release. A release tag also works. Never use `@main`. See
  [Choose and pin a version](VERSION-PINNING.md).
- `uses:` selects only the workflow file. The Terraform scan reads its settings and scripts from `scanning-repository` at
  `scanning-repo-ref`. The fix loop reads its scripts from `scanning_repo` at `scanning_repo_ref`. Set this input to the same commit as `uses:`.
- `code-security-scan.yml` has everything in its own file, so it has no such input.

### Give the permissions

A shared workflow can use fewer permissions than your file gives, but not more ([GitHub Docs: Reusing workflow configurations][gh-reuse]). If
one of its jobs asks for more, GitHub refuses the whole call. This is also so for a job that you turned off. Each section below lists the
permissions.

### Do not let one run cancel another
<a id="concurrency"></a>

`reusable-scan.yml` and `code-security-scan.yml` both use the concurrency group `${{ github.workflow }}-${{ github.ref }}` with
`cancel-in-progress: true`. In a shared workflow, these values are those of your file. This has two effects:

- Two calls from one of your workflow files, on the same branch, are in the same group. The newer one cancels the older one
  ([GitHub Docs: Control the concurrency of workflows and jobs][gh-concurrency]). A `strategy.matrix` over one call does this too. Put each call in a
  workflow file of its own, with its own `name:`, or run the calls one after the other with `needs:`.
- Do not give your own file the group `${{ github.workflow }}-${{ github.ref }}`. It is the same group, and GitHub cancels the run as a
  deadlock.

The fix loop uses the group `autonomous-fix-<pr_number>` with `cancel-in-progress: false`, so a fix that is running is never cancelled. GitHub keeps
only one waiting run in a group. A newer request for the same pull request replaces the one that waits, so not every request runs.

## The Terraform scan
<a id="reusable-scanyml"></a>

This is `reusable-scan.yml`. The picture shows the jobs of one run:

```mermaid
flowchart TB
    A["Your workflow file calls reusable-scan.yml"] --> B["Setup Scanning Tools: fetch settings and scripts at scanning-repo-ref"]
    B --> C["Trivy, Checkov, TFLint and, if turned on, Snyk"]
    C --> D["Aggregate Results: apply exceptions and the baseline, count CRITICAL and HIGH"]
    D --> E["Upload SARIF: send the results to code scanning"]
    D --> F["PR Comment: write the counts and up to 20 findings"]
    D --> G["Upload Metrics: keep the numbers for 90 days"]
```

### Inputs

You must set `cloud-provider`. You can leave out every other input. An input with the default `true` or `false` is a
boolean, and the others are strings.

| Input | Default | What it does |
|---|---|---|
| `cloud-provider` | none, required | `aws`, `azure` or `gcp`. Selects the settings for Checkov and TFLint. Another value fails the setup job |
| `terraform-directory` | `.` | The folder to scan. The Trivy check of settings, Snyk and Checkov scan it. The Trivy secret scan always starts at the root of the repository. In the secret scan, the built-in rules of Trivy skip Markdown files, and paths that look like tests or examples. Checkov leaves out every path that contains `examples` or `tests`. TFLint runs in each folder below it that has a `.tf` file |
| `scanning-repo-ref` | the tag of the same release | Commit, tag or branch of `scanning-repository` for the settings and scripts. Always set it if you pin `uses:` to a commit SHA. Releases before v2.3.4 have the default `v1.0.0`, which does not exist, so there you must set it |
| `scanning-repository` | `agenticcodingops/auto-code-scanning` | The repository with the settings and scripts. Set it if you call a fork or a mirror |
| `severity` | `CRITICAL,HIGH` | Which levels the Trivy check of settings reports. The secret scan always uses HIGH and CRITICAL. Checkov and TFLint do not read this input. Only CRITICAL and HIGH can fail the scan, so more levels here do not make it stricter. If you leave out CRITICAL or HIGH, Trivy does not report those findings, and they cannot fail the scan |
| `fail-on-findings` | `true` | With `true`, a CRITICAL or HIGH finding fails the scan, unless an exception or the baseline covers it. With `false`, findings do not fail it, but a scanner that does not finish still does |
| `apply-suppressions` | `true` | Applies the exceptions file from the base branch |
| `apply-baseline` | `true` | Applies `.scan-baseline/baseline.json` from the base branch |
| `checkov-skip-checks` | `""` | Checkov IDs to turn off, separated by commas, without spaces. They are added to the list in the settings of the cloud. Each must be an ID of Checkov itself, in the form `^CKV2?_[A-Z0-9]+_[0-9]+$`. A wrong one fails the setup job and is named in the error |
| `checkov-render-iter-count` | `""` | A positive number. Sets `RENDER_EDGES_DUPLICATE_ITER_COUNT` for Checkov only. A wrong value fails the setup job |
| `enable-snyk` | `false` | Also runs Snyk IaC. See [Add Snyk](#add-snyk) |
| `upload-sarif` | `true` | Uploads the results to code scanning |
| `allow-sarif-upload-errors` | `false` | With `true`, an upload that fails does not fail the scan |
| `post-pr-comment` | `true` | Writes a new comment at every run on a `pull_request` event |
| `upload-metrics` | `true` | Keeps the file `scan-metrics-<cloud-provider>-<run_id>` for 90 days |
| `allow-legacy-exceptions` | `false` | Accepts exceptions in format 1.0. Only for [a reviewed migration](CONSUMER-MIGRATION.md#scan-policy-and-occurrence-approval-migration) |
| `allow-inline-checkov-skips` | `false` | Accepts every `checkov:skip` comment in the code. Without it, only [comments that were already reviewed](CONSUMER-MIGRATION.md#trusted-base-inline-skip-migration) count |

This example turns three Checkov rules off. Put it under `with:`, and keep `scanning-repo-ref` equal to the commit in `uses:`:

```yaml
checkov-skip-checks: "CKV_AZURE_35,CKV2_AZURE_1,CKV_TF_1"
checkov-render-iter-count: "20"
```

The summary of the setup job shows the complete list and the number. The
[list of Checkov policies for Terraform](https://www.checkov.io/5.Policy%20Index/terraform.html) has all IDs.

### Outputs

"Active" means that neither an exception nor the baseline covers the finding.

| Output | Value |
|---|---|
| `findings-count` | Number of active findings of every severity, secrets included |
| `critical-count` | Number of active CRITICAL findings |
| `high-count` | Number of active HIGH findings |
| `scan-passed` | `true` if every required report is complete, and there is no active CRITICAL or HIGH finding or `fail-on-findings` is `false`. Otherwise `false` |
| `sarif-uploaded` | `true` if at least one of the four uploads worked, otherwise `false`. Empty if `upload-sarif` is `false` |

### Permissions
<a id="permissions-to-grant-on-the-calling-job"></a>

Give all four, also when you turn the upload or the comment off:

| Permission | What needs it |
|---|---|
| `contents: read` | Every job |
| `actions: read` | The upload, which reads the workflow run in a private repository |
| `security-events: write` | The upload |
| `pull-requests: write` | The comment |

### Which findings fail the scan
<a id="the-gate-counts-critical-and-high-only"></a>

With `fail-on-findings: true`, the default, active CRITICAL and HIGH findings fail the job `Aggregate Results`. MEDIUM and LOW findings are in the comment and in code scanning, but never fail
it. TFLint findings are not sent to code scanning. This is the severity that counts for each tool:

| Tool | Severity |
|---|---|
| Trivy | The severity from Trivy |
| Checkov | The `severity` in the report, or HIGH if there is none |
| TFLint | `error` is HIGH, `warning` is MEDIUM, `info` and `notice` are LOW. So a rule at level `error` can fail the scan |
| Snyk | The severity from Snyk |

[Severity levels](SEVERITY-MAPPING.md) has the rules for every tool.

### When a scanner does not finish
<a id="scanner-health-and-secret-findings"></a>

The job `Aggregate Results` runs after every scanner. It checks that each required job worked and that each report is there and valid. If a report is
missing or broken, or a scanner reports an error, the scan fails, also with `fail-on-findings: false`. Secret findings count like the others.

### Where the settings come from
<a id="scanner-configuration"></a>
<a id="configs-come-from-the-reviewed-platform-revision"></a>

The settings of the scanners come from this platform, at `scanning-repo-ref`. If you call a fork or a mirror with `uses:`, also set
`scanning-repository`. Otherwise the settings and scripts still come from here. Your workflow must be able to read that repository. This one is
public and needs nothing more.

Your own ignore files and settings, the exceptions file and the baseline come from the base commit of the pull request, which is already reviewed and merged. The pull request's own
changes to them do not count yet. The same is so for a Terraform comment that turns a rule off: see
[Comments in Terraform code](SUPPRESSION-GOVERNANCE.md#comments-in-terraform-code).

From version 3.2.0, this covers files with the name of a settings file in every folder. If such a file is also a template that Trivy scans, the scan reads
the version of the pull request too. The Trivy check of settings also takes `.terraform/modules/modules.json` from the base commit. The secret scan reads the one
of the pull request.

The scan does not use the Checkov and TFLint files in your `.scanning/configs/` folder. The local Checkov
hooks read `.checkov.yaml` there. `.tflint.hcl` is there only for reference: the local hook reads the file that `SCAN_TFLINT_CONFIG` names. To turn off a Checkov rule on GitHub, use `checkov-skip-checks`.

### Ignore comments in the code
<a id="inline-ignore-comments"></a>

From version 3.2.0, a `trivy:ignore`, `tfsec:ignore` or `tflint-ignore` comment that a pull request adds does not hide its finding. The finding is in the report
and can fail the scan. Comments that are already on the base branch still work. See
[Ignore comments of Trivy and TFLint](SUPPRESSION-GOVERNANCE.md#inline-ignore-comments) for what an approval covers, and for the limits.

To compare, the scan runs these scanners again, so the jobs take longer. The Trivy job has a limit of 40 minutes, and the TFLint job a limit of 25 minutes. With
an ignore comment, a Helm chart and a folder that the normal scan skips, the Trivy job runs about 20 scans. Without such a folder, it runs fewer than 10.

### Exceptions and the baseline
<a id="suppressions-and-baseline"></a>

Each entry names exactly one finding with its fingerprint, and `file_pattern` can limit it more. If one entry in the exceptions file is not valid, the scan
fails and no entry counts. [Approve an exception](SUPPRESSION-GOVERNANCE.md) has the rules for approval and dates.

### What a run leaves behind

- In code scanning, the categories `trivy-iac`, `trivy-secrets`, `checkov` and `snyk-iac`. You cannot rename them. For one commit, a later upload with the same
  tool and category replaces the earlier one, and two such uploads in one run fail it
  ([GitHub Docs: Uploading a SARIF file to GitHub][gh-sarif]). So if you call this workflow twice for one commit, for example for two clouds, code scanning
  shows only one result.
- On a pull request, the comment "Security Scan Results" with the number of findings for each severity, the number that exceptions and the baseline
  cover, and up to 20 active findings, the most severe first.
- For one day, the files `scanning-configs`, `trivy-results`, `checkov-results`, `tflint-results`, `snyk-results` (if Snyk ran) and `aggregated-results`. The
  last one holds `aggregated.json`, with the `tool`, `rule_id`, `severity`, `file`, `suppressed` and `baseline` of every finding.
- In the job summaries, the versions of Trivy and its rules, and of TFLint and its rules.

If a report for code scanning is over 25 MiB or has more than 5,000 results, each run in it keeps its 5,000 most severe results and gets one more result named
`scan-truncation-warning`. A file with several runs can still hold more than that.

An upload that fails also fails the job `Upload SARIF`. If your repository can live without code scanning, set `allow-sarif-upload-errors: true`. This does not
relax the checks of the scanners and their reports.

### Add Snyk

You need a Snyk licence and a token for its API. Store the token as the secret `SNYK_TOKEN`, and add `enable-snyk: true` to your workflow file:

```yaml
jobs:
  security:
    permissions:
      contents: read
      actions: read
      security-events: write
      pull-requests: write
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.1.7 # x-release-please-version
    with:
      terraform-directory: "."
      cloud-provider: "aws"
      scanning-repo-ref: "v3.1.7" # x-release-please-version
      enable-snyk: true
    secrets:
      SNYK_TOKEN: ${{ secrets.SNYK_TOKEN }}
```

Replace both `v3.1.7` with [the commit SHA of the release](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to). <!-- x-release-please-version -->

The job installs an exact version from npm, `snyk@1.1308.4`. Releases up to v2.3.2 installed the latest version at each run. `SNYK_TOKEN` is the only secret of this
workflow, and only this job reads it.

## The scan of application code
<a id="code-security-scanyml"></a>

This is `code-security-scan.yml`. Its jobs are `Detect languages`, one `Semgrep` job for each language, and `Secret scan`.
[Scan application code](APP-CODE-SCANNING.md) explains the settings in `scan-config.yaml`.

### Inputs for application code

| Input | Type | Required | Default | What it does |
|---|---|---|---|---|
| `languages` | string | no | `""` | `csharp`, `typescript` or both, separated by a comma. Another value fails the job. If empty, the workflow reads `scan-config.yaml` from the base branch, and scans each of the two that has `enabled: true`. If it cannot read that file, the job fails |
| `severity` | string | no | `ERROR` | One level of Semgrep: `INFO`, `WARNING` or `ERROR`. Semgrep reports rules of exactly this level, not of the levels above it. An empty text means every level. Do not write two levels: with `ERROR,WARNING`, Semgrep stops and the job fails |
| `category-prefix` | string | no | `scan-` | The start of the names in code scanning: `<prefix>semgrep-<language>` and `<prefix>trivy-secrets`. An empty text gives `scan-`. If you leave `languages` empty and `scan-config.yaml` sets `ci.sarif.category_prefix`, that value replaces this input |
| `semgrep-version` | string | no | `1.184.0` | The version of Semgrep to install |
| `scan-directory` | string | no | `.` | The folder or file to scan, for Semgrep and Trivy. It must exist in your repository. A path that starts with `-` or `/`, or has `..` as one of its parts (such as `../app`), a backslash or a control character, is refused, and so is a link that leaves the repository |
| `run-secret-scan` | boolean | no | `true` | Runs the Secret scan job: Trivy 0.76.2 looks for CRITICAL and HIGH secrets in `scan-directory`, without `node_modules`, `dist`, `build`, `bin`, `obj` and `.terraform` |
| `fail-on-findings` | boolean | no | `true` | With `true`, a Semgrep finding at `severity`, or a CRITICAL or HIGH secret, fails its job |
| `upload-sarif` | boolean | no | `true` | Uploads each result to code scanning. An upload that fails does not fail the job |
| `preserve-sarif-artifact` | boolean | no | `false` | Also keeps the complete reports as files of the run for one day. See [Keep the reports](#keep-the-reports) |

Semgrep uses the rules `p/csharp` and `p/typescript`. No input changes them. The scan ignores `nosemgrep` comments in the code.

### Output

`languages-scanned` is a JSON list, for example `["csharp", "typescript"]`, or `[]`.

This workflow has no secrets.

### Permissions for application code

Give `contents: read`, `actions: read` and `security-events: write`, also with `upload-sarif: false`, because the jobs always ask for them. The shipped file
also gives `pull-requests: write`. The workflow writes no comment and does not need it, but it does no harm.

### Keep the reports

With `preserve-sarif-artifact: true`, the run keeps the files `<prefix>semgrep-<language>-sarif` and `<prefix>trivy-secrets-sarif` for one day. Each holds the
complete report, and a file `.category` with the name used in code scanning.

Everyone who can read the repository can download them, with the exact place of each problem. That can be more people than can see the alerts in code scanning. So
this is off, also with `upload-sarif: false`. If you call the workflow several times in one run, use a different `category-prefix` for each.

## The fix loop
<a id="autonomous-fixyml"></a>

This is `autonomous-fix.yml`. Read [Let an agent propose a fix](FIX-LOOP.md) and [Security model](SECURITY-MODEL.md) before you turn it on. The
`if:` in your workflow file decides who can start it. The workflow also refuses a start by `github-actions[bot]`, because every workflow acts with that name.

Its jobs are `Read fix_loop config`, `Analyze and propose patch`, `Build verify (no credentials)`, `Gate, scan, commit, push` and `Flag for human review`. The
job that builds the changed code holds no secret. The job that pushes runs no code of the project: it checks the paths, scans the changed files for secrets with Trivy, and
pushes exactly what it checked. The loop does not run the Terraform scan or the scan of application code itself.

### Inputs of the fix loop

You must set `pr_number`. You can leave out the other inputs. All four are strings.

| Input | Default | What it does |
|---|---|---|
| `pr_number` | none, required | The number of the pull request, digits only. A pull request from a fork is refused |
| `config_path` | `scan-config.yaml` | The settings file in your repository. It is read from the base commit of the pull request, or from the default branch at a start by hand, never from the pull request itself. The loop runs only if `fix_loop.enabled` is `true` there |
| `scanning_repo` | `agenticcodingops/auto-code-scanning` | The repository with the shared scripts. Set it if you call a fork or a mirror |
| `scanning_repo_ref` | the tag of the same release | The commit or tag of `scanning_repo`. Set it to the same value as in `uses:` |

It has no outputs.

### Secrets of the fix loop

| Secret | Required | What it is for |
|---|---|---|
| `AUTOFIX_TOKEN` | yes | Pushes the fix to the branch of the pull request. Only that one step reads it. Use a fine-grained token for this repository only, with Contents: Read and write. Do not add access to workflows: a fix to a workflow file must fail. See [Create the secrets](FIX-LOOP.md#1-create-the-secrets) |
| `ANTHROPIC_API_KEY` | no | The key for the agent. Only that step reads it |
| `CLAUDE_CODE_OAUTH_TOKEN` | no | You can use this in place of `ANTHROPIC_API_KEY` |

The workflow does not check that you set one of the two last secrets. Without both, the agent makes no change, and the run ends without a fix and without a
label.

### Permissions of the fix loop

| Permission | What needs it |
|---|---|
| `contents: read` | The jobs that read the settings, propose, build and push |
| `pull-requests: write` | The label and the comment for a person |
| `actions: read` | The job that proposes the fix, which reads the runs of your workflows |
| `issues: write` | The label and the comment for a person |

The shipped file gives these four to its job `fix`, and nothing to the rest of the workflow. Keep them. Files copied from v2.3.6 or earlier give only
`contents: read`: add the other three.

## The report on pinned versions
<a id="pin-freshness-workflow"></a>

This is `pin-freshness.yml`. Its inputs are `manifest-path` (default `.github/pin-freshness.json`), `issue-title` (default `Weekly pin freshness`) and
`scanning-repo-ref`, which you set to the same SHA as in `uses:`. It needs `contents: read`, `issues: write` and `pull-requests: read`, and no secret of your own. It
changes only its own issue, and does not close or reopen it. In this repository it runs on Mondays at 08:23 UTC.
[Pin freshness](PIN-FRESHNESS.md) has the format of the file, a test on your computer and a complete workflow file.

## More detail

- [GitHub Docs: Reusing workflow configurations][gh-reuse]
- [GitHub Docs: GITHUB_TOKEN][gh-token]
- [GitHub Docs: Control the concurrency of workflows and jobs][gh-concurrency]
- [GitHub Docs: Uploading a SARIF file to GitHub][gh-sarif]

## Next step

Before you change a workflow file, [pin the release](VERSION-PINNING.md#pin-the-workflow-files) that it calls.

[gh-reuse]: https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations
[gh-token]: https://docs.github.com/en/actions/concepts/security/github_token
[gh-concurrency]: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
[gh-sarif]: https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/uploading-a-sarif-file-to-github
