# auto-code-scanning

[![CI - Self Test](https://github.com/agenticcodingops/auto-code-scanning/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/agenticcodingops/auto-code-scanning/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/agenticcodingops/auto-code-scanning?sort=semver)](https://github.com/agenticcodingops/auto-code-scanning/releases/latest)
[![License: Apache-2.0](https://img.shields.io/github/license/agenticcodingops/auto-code-scanning)](LICENSE)

**Ready-made security checks for Terraform, C# and TypeScript/JavaScript repositories.**
Add the one workflow file that fits your code, and GitHub Actions scans each pull request
with open-source tools: Trivy, Checkov and TFLint for Terraform, Semgrep for C# and
TypeScript/JavaScript, and a Trivy secret scan with both. You can also add local Git
hooks, which check SQL too, to stop a problem before the code leaves your machine.

**[Start here: add one file](#start-here-add-one-file)** ·
[What it does not cover](#what-it-does-not-cover) ·
[All the guides](docs/README.md)

<p align="center">
  <img src="docs/images/checkpoints.svg" width="520" alt="Four checkpoints from top to bottom. On your machine, optional and set up later: when Claude Code edits a file, it is checked for secrets and against C# and TypeScript rules, and Claude Code gets the finding. At git commit: secrets, critical Terraform issues, C#, TypeScript and SQL, and a finding blocks the commit. At git push: Terraform with Checkov and TFLint, and a .NET build, and a finding blocks the push. On GitHub, after you add one file, marked Start here: a pull request is scanned for Terraform, or for C# and TypeScript, with a secret scan in both cases, and a blocking finding fails the check. You decide: make the check required, and a failed check stops the merge.">
</p>

## Start here: add one file

Pick the file for your code: **Terraform** is shown first, and **C# or
TypeScript/JavaScript** opens just below it.

**For Terraform**, save this as `.github/workflows/terraform-scan.yml`. Set
`cloud-provider` to `aws`, `azure` or `gcp`. Then open a pull request that adds the file.
There is nothing to install, and the scan needs no repository secret and no other setup
file. You can delete the comment after the version number.

```yaml
name: Terraform Security Scan

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  actions: read
  security-events: write
  pull-requests: write

jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.1.7 # x-release-please-version
    with:
      cloud-provider: aws
```

<details>
<summary><b>For C# or TypeScript/JavaScript</b>, use this file instead, or add it as well</summary>

Save it as `.github/workflows/code-security-scan.yml`, and keep only the languages you
use (`typescript` also covers JavaScript). Keep the two scans in separate files with different names: two calls from one
workflow can cancel each other.

```yaml
name: Code Security Scan

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  actions: read
  security-events: write

jobs:
  code-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/code-security-scan.yml@v3.1.7 # x-release-please-version
    with:
      languages: csharp,typescript
```

By default this scan reports only the Semgrep rules marked `ERROR`, plus CRITICAL and HIGH
secrets. It posts no pull request comment: read the findings in the job log or in GitHub
code scanning.

</details>

The Terraform scan writes its result as a comment on the pull request. A critical or high
finding fails the check; medium and low findings do not. By default Trivy reports only
critical and high, and the comment lists up to 20 findings.

<p align="center">
  <img src="docs/images/pull-request-comment.png" width="520" alt="The top of a pull request comment by the github-actions bot, headed Security Scan Results. Critical 0, high 0, medium 20, low 0. Tools: Trivy, Checkov, tflint. Suppressions applied: 0. Baseline filtered: 0. Below, the opened Top findings list, with a File and a Rule column. Its first five rows: main.tf, outputs.tf and variables.tf, each with terraform_standard_module_structure; versions.tf with terraform_required_version; modules/database/main.tf with azurerm_resources_missing_prevent_destroy. The picture ends there.">
</p>

A real comment from [a pull request in
azure-wordpress](https://github.com/agenticcodingops/azure-wordpress/pull/230#issuecomment-8075360694),
25 December 2026, cropped: the list has more rows and columns. That repository uses a
fuller setup, but the comment has the same format.

### Before you rely on it

- **Old findings count too.** The scan covers files already in the repository, not only
  your change, so the first run can fail. To look first, add `fail-on-findings: false`
  under `with:`, and remove it later. A Terraform scan that cannot finish still fails.
  In the C# and TypeScript file, this setting also removes the findings from the job log,
  so use it there only if you can read them in GitHub code scanning.
- **A failed check does not stop a merge by itself.** Make the checks
  [required in branch protection](docs/consumer-repo-setup-guide.md#branch-protection).
- **Private repository without GitHub code scanning?** Add `upload-sarif: false` under
  `with:`. The scan and its pass or fail result still work.
- **Never use `@main`.** Use a release tag (currently `v3.1.7`), and then <!-- x-release-please-version -->
  [pin the commit](#pin-a-version).

## What it does not cover

- The hosted scans check **Terraform, C# and TypeScript/JavaScript**. The Terraform scan
  also checks other infrastructure files that Trivy recognises, such as Dockerfiles and
  Kubernetes manifests. SQL is checked only by a local hook. Code in any other
  programming language gets only the secret scan.
- **Test and example folders get fewer checks.** Checkov skips every path that contains
  `examples` or `tests`, and Semgrep skips folders named `test` or `tests` by default.
  Trivy's Terraform checks and TFLint still read those files.
- **The secret scan has gaps.** Trivy skips most test and example paths, and Markdown
  files, so a secret there can go unreported.
- A pass means that no scanner reported a blocking finding. It does not prove that the
  code is safe.

## Where to go next

| I want to | Read |
| --- | --- |
| Turn the first scan into a required check | [Use only the pull request check](docs/CI-ONLY.md) |
| Block bad commits and pushes on my machine | [Quick start](docs/QUICK-START-5MIN.md), after the [prerequisites](docs/PREREQUISITES.md) |
| See the files a finished setup adds | [Examples](examples/) |
| Change what the scans check or block | [Reusable workflows](docs/REUSABLE-WORKFLOWS.md) |
| Deal with a finding that is wrong, or accept a risk | [Handle a false positive](docs/FALSE-POSITIVES.md) |
| Fix a blocked commit or a failed scan | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Read everything in order | [Documentation index](docs/README.md) |

## What it enforces

The platform has two layers:

- **Layer A: scanning** (always on). Local Git hooks and reusable CI workflows run the
  scanners, and each one blocks at its own documented threshold.
- **Layer B: the AI fix loop** (opt-in, off by default). On a pull request you label,
  an AI agent proposes a minimal fix. Separate jobs build it without secrets and check
  it before anything is pushed.

The same four checkpoints as in the picture, in more detail:

| Checkpoint | What it does |
| --- | --- |
| **Claude Code edits a file** (in-session hooks) | Hooks from `templates/claude/` scan the edit, so that the agent can fix it before it says it is done. |
| **`git commit`** (pre-commit hooks) | Scans the staged changes. Findings and incomplete scans block the commit by default. |
| **`git push`** (pre-push hooks) | Runs deeper checks (for example Checkov, TFLint, a .NET build) on the exact commits being pushed. |
| **Pull request**, and each push to `main` (CI reusable workflows) | The authoritative check: uploads SARIF reports to code scanning, comments on the PR (Terraform only) and fails the check on blocking findings. |

Local hooks give fast feedback; CI is the backstop. A clean local run does not replace
the hosted checks. CI treats code written by people and by AI coding agents the same.

A full setup keeps each project's settings in one file, `scan-config.yaml`: languages,
build settings, the path of the exceptions file and the fix loop. [Architecture](docs/ARCHITECTURE.md)
shows both layers in detail, with diagrams.

## How it works

### Local hooks

[Lefthook](https://github.com/evilmartians/lefthook) is the default local hook runner;
[pre-commit](https://pre-commit.com/) is a supported alternative. Both call the same
`hooks/dispatcher.sh`. It checks the `local_hooks_enabled` switch in `scan-config.yaml`,
detects the operating system and runs the right implementation (`.ps1` on Windows,
`.sh` on Linux and macOS). Commit hooks scan the staged content; push hooks scan the
exact commits being pushed. Setup errors and incomplete scans block rather than pass.
See the [hook reference](docs/HOOK-REFERENCE.md) and its
[exit-code contract](docs/HOOK-REFERENCE.md#exit-code-contract).

To install the hooks, follow the [quick start](docs/QUICK-START-5MIN.md) or the full
[setup guide](docs/SETUP-GUIDE.md).

> **Commit your changes before you run setup.** It replaces `lefthook.yml`, `hooks/`,
> `schemas/`, shared `scripts/` and scanner policy files without asking. It also replaces
> the two workflow files above if you saved them under those names.

#### Choose a tier

| Tier | Hooks with `--hooks-runner pre-commit` | Fix loop |
| --- | --- | --- |
| **starter** | Trivy secrets, file hygiene, `terraform fmt` | off |
| **standard** (recommended) | adds Gitleaks, CRITICAL IaC, TFLint, `terraform validate` | off |
| **strict** | adds full IaC, strict Checkov, suppression validation | on in `scan-config.yaml`; still needs setup with `--enable-fix-loop`, secrets and a trigger |

Lefthook, the default runner, installs the same hooks, application-code hooks
included, for every tier. A tier does not change CI thresholds. See
[tier selection](docs/SETUP-GUIDE.md#2-choose-a-tier-and-runner) and the
[tier upgrade guide](docs/TIER-UPGRADE-GUIDE.md).

### CI workflows

Your repository calls the reusable workflows from small caller workflows:

- `reusable-scan.yml` scans Terraform with Trivy, Checkov, TFLint and optionally Snyk,
  then combines the results, applies your exceptions and baseline, and fails on
  blocking findings.
- `code-security-scan.yml` scans application code with Semgrep per language, plus a
  secret scan.

Each tool except TFLint uploads its own SARIF report (Static Analysis Results Interchange
Format) to GitHub code scanning under a separate category. TFLint findings appear in the
combined Terraform result. Inputs, outputs and permissions for
every workflow are in [REUSABLE-WORKFLOWS](docs/REUSABLE-WORKFLOWS.md).

### The AI fix loop (opt-in)

The loop needs `fix_loop.enabled: true` on the base branch. On a pull request with the
`ai-autofix` label, a review or review comment from a trusted person or review bot starts
`autonomous-fix.yml`. Adding the label alone starts nothing. A maintainer can also start
it by hand for one pull request, with no label. It runs separate jobs:

- The **analysis** job has a read-only token and no push credentials. The agent writes
  a patch, which is scanned for secrets.
- A separate **verification** job builds the patch without secrets.
- The **publication** job runs no project code. It checks that the patch only touches
  allowed paths, scans the changed files, and pushes. Otherwise it labels the PR
  `needs-human-review`.

The settings are read from the base branch, so a pull request cannot turn the loop on
or widen it through its own changes. Read [FIX-LOOP](docs/FIX-LOOP.md) and the
[security model](docs/SECURITY-MODEL.md) before you enable it.

### Your repository and the platform

Your repository **references** the reusable workflows by a pinned SHA and **vendors**
(copies byte for byte) `hooks/`, `schemas/` and the shared `scripts/` from the same
release. To upgrade, move every pin together and copy the files again. Scanner rules
and first-run caches can still need network access. When you upgrade across releases,
read [consumer migration](docs/CONSUMER-MIGRATION.md) and the [changelog](CHANGELOG.md).

## Pin a version

Pinning is a two-step story:

1. The files above and the shipped templates pin the current release **tag**:
   for example `uses: …/reusable-scan.yml@v3.1.7` in a caller workflow and <!-- x-release-please-version -->
   `rev: v3.1.7` in a pre-commit configuration. <!-- x-release-please-version -->
2. After setup, replace each tag with the full 40-character **commit SHA** that tag
   points to, and pass the same SHA as `scanning-repo-ref` (or `scanning_repo_ref` for
   the fix loop). A SHA cannot be moved; a tag could be. In the Terraform file above, add
   `scanning-repo-ref: <the same SHA>` under `with:`. The C# and TypeScript file has no
   such input.

[VERSION-PINNING](docs/VERSION-PINNING.md) shows how to find the SHA and how to upgrade.
What changed in each release is in the [changelog](CHANGELOG.md).
Only exact version tags such as `v3.1.7` are published. There is no floating major tag <!-- x-release-please-version -->
such as `v3`, so `@v3` does not resolve.

## Repository structure

<details>
<summary>Show the folders</summary>

```text
auto-code-scanning/
├── scan-config.yaml                # language, build and fix_loop settings
├── schemas/                        # JSON schemas for scan-config and exception files
├── .pre-commit-hooks.yaml          # pre-commit manifest (alternative runner)
├── hooks/                          # dispatcher.sh + per-tool .sh/.ps1 + lib/
├── .github/workflows/              # reusable-scan, code-security-scan, autonomous-fix and this repo's CI
├── templates/                      # tier configs, Lefthook, pre-commit, Claude Code bundle, caller workflows
├── scripts/                        # setup, scanning, baseline and validation scripts
├── configs/                        # per-cloud IaC tool configs (aws/azure/gcp/common)
├── tests/                          # fixtures, Python, Pester and integration tests
├── docs/                           # documentation (start with docs/README.md)
└── archive/                        # historical material, not maintained
```

</details>

## Contributing, security and license

- **Contributing:** read [CONTRIBUTING](CONTRIBUTING.md) and the
  [Code of Conduct](CODE_OF_CONDUCT.md).
- **Security:** report vulnerabilities privately as described in [SECURITY](SECURITY.md).
  Do not open a public issue.
- **License:** [Apache License 2.0](LICENSE).
