# auto-code-scanning

[![CI - Self Test](https://github.com/agenticcodingops/auto-code-scanning/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/agenticcodingops/auto-code-scanning/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/agenticcodingops/auto-code-scanning?sort=semver)](https://github.com/agenticcodingops/auto-code-scanning/releases/latest)
[![License: Apache-2.0](https://img.shields.io/github/license/agenticcodingops/auto-code-scanning)](LICENSE)

Ready-made security checks for Terraform, C# and TypeScript/JavaScript repositories.
Add the one workflow file that fits your code, and GitHub Actions scans each pull request
with open-source tools: Trivy, Checkov and TFLint for Terraform, Semgrep for C# and
TypeScript/JavaScript, and a Trivy secret scan with both. You can also add local
checks, which cover SQL too, to stop a problem before the code leaves your computer.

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
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.2.0 # x-release-please-version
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
    uses: agenticcodingops/auto-code-scanning/.github/workflows/code-security-scan.yml@v3.2.0 # x-release-please-version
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

- The scan covers the files already in the repository, not only your change, so the first
  run can fail on old findings. To look first, add `fail-on-findings: false`
  under `with:`, and remove it later. A Terraform scan that cannot finish still fails.
  In the C# and TypeScript file, this setting also removes the findings from the job log,
  so use it there only if you can read them in GitHub code scanning.
- A failed check does not stop a merge by itself. You must
  [make the check required](docs/CI-ONLY.md#4-merge-then-require-the-check).
- If your repository is private and has no GitHub code scanning, add `upload-sarif: false`
  under `with:`. The scan and its pass or fail result still work.
- Never use `@main`. Use a release tag (currently `v3.2.0`), and then <!-- x-release-please-version -->
  [pin the commit](#pin-a-version).

## What it does not cover

- The hosted scans check Terraform, C#, TypeScript and JavaScript. The Terraform scan
  also checks other infrastructure files that Trivy recognises, such as Dockerfiles and
  Kubernetes manifests. SQL is checked only by a local check. Code in any other
  programming language gets only the secret scan.
- Test and example folders get fewer checks. Checkov skips every path that contains
  `examples` or `tests`, and Semgrep skips folders named `test` or `tests` by default.
  Trivy's Terraform checks and TFLint still read those files.
- The secret scan has gaps. Trivy skips most test and example paths, and Markdown
  files, so a secret there can go unreported.
- A pass means that no scanner reported a blocking finding. It does not prove that the
  code is safe.

## Pin a version

Pin in two steps:

1. The files above and the shipped templates pin the current release tag:
   for example `uses: …/reusable-scan.yml@v3.2.0` in a workflow file and <!-- x-release-please-version -->
   `rev: v3.2.0` in a pre-commit configuration. <!-- x-release-please-version -->
2. After your first scan, replace each tag with the full 40-character commit SHA that the tag
   points to. A tag can be moved to another commit; a SHA cannot. In the Terraform file above, also add
   `scanning-repo-ref: <the same SHA>` under `with:`. The fix loop calls this setting
   `scanning_repo_ref`. The C# and TypeScript file has no such setting.

[Make the check required](docs/CI-ONLY.md#3-pin-the-exact-commit) shows the commands that print the
SHA. What changed in each release is in the [changelog](CHANGELOG.md).
Only exact version tags such as `v3.2.0` are published. There is no moving tag <!-- x-release-please-version -->
for a major version, such as `v3`, so `@v3` does not work.

## When the checks run

The pull request check above is one of four checkpoints in the picture. The other three run on your
computer, and you set them up separately.

| Checkpoint | What it does |
| --- | --- |
| Claude Code edits a file | Scans the edit, so that Claude Code can fix a problem before it says it is done. |
| `git commit` | Scans the staged changes. A finding, or a scan that cannot finish, blocks the commit by default. |
| `git push` | Runs slower checks on the exact commits that you push, for example Checkov, TFLint and a .NET build. |
| Pull request, and each push to `main` | Scans the repository on GitHub, uploads SARIF reports (a standard file format for scan results) to code scanning, comments on the pull request (Terraform only) and fails on blocking findings. |

Local checks give quick feedback. The pull request check still runs and decides. It treats
code written by people and by coding agents the same.

### Local checks

[Lefthook](https://github.com/evilmartians/lefthook) runs the local checks by default, and
[pre-commit](https://pre-commit.com/) is a supported alternative. The settings of your project,
such as its languages and build folders, are in one file, `scan-config.yaml`.
You choose a starting set of settings, called a tier: starter, standard or strict. A tier does not
change what blocks a pull request.

> **Commit your changes before you run set-up.** It replaces `lefthook.yml`, `hooks/`,
> `schemas/`, shared `scripts/` and scanner policy files without asking. It also replaces
> the two workflow files above if you saved them under those names.

[Scan on your own computer](docs/QUICK-START-5MIN.md) installs the local checks.
[Local checks, one by one](docs/HOOK-REFERENCE.md) says what each one does.

### The fix loop

The fix loop is optional and off by default. On a pull request with the label `ai-autofix`, a review
or a review comment from a trusted person or review app starts it. The label alone starts nothing. A
maintainer can also start it by hand, without the label. An AI agent proposes a small fix. Separate
jobs build the fix without secrets and check it before anything is pushed. If one of these jobs or the
agent's job fails, or the fix touches a file it may not change, the pull request gets the label
`needs-human-review`, or the one that you set in `fix_loop.human_review_label`. If the loop cannot read its settings, it stops before that and sets no label: look
at the run on the Actions tab. The settings of the loop come from the base branch, so a pull request
cannot change the rules for itself. Read the
[security model](docs/SECURITY-MODEL.md) before you follow [Let an agent propose a
fix](docs/FIX-LOOP.md).

### How the parts fit together

Your repository calls the shared workflows by a pinned commit. It keeps its own exact copies of
`hooks/`, `schemas/` and the shared `scripts/`, from the same release. When you upgrade, move
every pin together and copy the files again. [How it fits together](docs/ARCHITECTURE.md) has the
details, and [Workflow inputs and outputs](docs/REUSABLE-WORKFLOWS.md) lists every setting of the
workflows.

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
├── templates/                      # tier settings, Lefthook, pre-commit, Claude Code hooks, workflow files
├── scripts/                        # setup, scanning, baseline and validation scripts
├── configs/                        # per-cloud IaC tool configs (aws/azure/gcp/common)
├── tests/                          # fixtures, Python, Pester and integration tests
├── docs/                           # documentation (start with docs/README.md)
└── archive/                        # historical material, not maintained
```

</details>

## Contributing, security and licence

To contribute, read [CONTRIBUTING](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Report a vulnerability in private, as
[SECURITY](SECURITY.md) describes, and not in a public issue. The licence is the
[Apache License 2.0](LICENSE).

## Next step

[Make the check required](docs/CI-ONLY.md): read the result of your first scan, pin the commit, and
make GitHub stop a merge when the check fails. For any other task, use the
[list of guides](docs/README.md).
