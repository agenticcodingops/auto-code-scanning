# Overview

## Status

The current release ships always-on local Git hooks, Claude Code in-session hooks, reusable GitHub Actions workflows for Terraform and application security scanning, and an opt-in AI fix loop that is off by default ([README](../../README.md#when-the-checks-run), [version file](../../version.txt)).

## Install

After cloning the platform repository at a release tag and installing the locked scanners (`trivy`, `tflint`, `gitleaks`), a newcomer sets up a consumer repository from its root with:

```bash
# Terraform on AWS
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier starter

# Application code (C# and TypeScript)
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier starter
```

The command replaces existing files without asking, so commit your work first. It renders `scan-config.yaml`, vendors `hooks/`, `schemas/`, and shared `scripts/`, copies the runner manifest and thin caller workflows, and runs setup verification when `pwsh` is installed ([Scan on your own computer](../QUICK-START-5MIN.md#4-commit-your-work-then-run-set-up), [setup guide](setup.md#4-run-setup-in-the-consumer-repository)).

## What it does

Terraform, C#/.NET, TypeScript/JavaScript and SQL repositories can need several scanners, locally and on pull requests ([README](../../README.md#auto-code-scanning)).
The problem applies to code written by people and AI agents ([README](../../README.md#when-the-checks-run)).
The intended user is a repository team that wants one check configuration ([README](../../README.md#local-checks)).

This repository supplies local Git hooks, Claude Code edit hooks and reusable GitHub Actions workflows ([README](../../README.md#when-the-checks-run)).
It runs Trivy, Checkov, TFLint, Gitleaks and Semgrep, plus language tools ([Tools every repository needs](../PREREQUISITES.md#tools-every-repository-needs), [Tools by repository type](../PREREQUISITES.md#tools-by-repository-type)).
The consumer repository records enabled languages, build settings, the suppression file path and fix-loop settings in `scan-config.yaml` ([How it fits together](../ARCHITECTURE.md#one-settings-file)).
Consumers reference hosted reusable workflows at a pinned revision and vendor the release's hooks, schemas and shared scripts ([README](../../README.md#how-the-parts-fit-together)).

The always-on scans can block a commit, push or CI check when it finds a blocking result or cannot complete a scan ([hook contract](../HOOK-REFERENCE.md#exit-code-contract)).
An opt-in fix loop prepares, verifies and publishes an AI patch in separate jobs ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
People still choose the tier and runner, approve policy and workflow adoption in two pull requests, configure branch protection, approve suppressions, and decide whether to enable or trigger the fix loop ([Complete set-up](../SETUP-GUIDE.md#1-choose-a-tier-a-runner-and-your-languages), [Roll out to a team](../ADOPTION-PLAYBOOK.md), [Approve an exception](../SUPPRESSION-GOVERNANCE.md), [fix loop](../FIX-LOOP.md#4-decide-who-can-start-it)).

## Lifecycle coverage

Across the seven lifecycle stages (**Research, Plan, Build, Test, Deploy, Platform, Observe**), this repository covers **Build** and **Test**, and contributes **Platform** and **Observe** outputs:

- **Build:** local pre-commit hooks, pre-push hooks, Claude Code in-session hooks, and the opt-in patch proposal of the fix loop act while code is written and before changes merge ([Work with the checks every day](../DEVELOPER-WORKFLOW.md), [Check edits in Claude Code](../../templates/claude/README.md), [fix loop](../FIX-LOOP.md)).
- **Test:** reusable CI workflows act as the pull-request and push gate, the fix-loop `verify` job runs an unsecretized build command when configured, and this repository's own CI suite self-tests hooks, scripts, workflows, and fixtures ([Workflow inputs and outputs](../REUSABLE-WORKFLOWS.md), [CI workflow](../../.github/workflows/ci.yml)).
- **Platform and Observe:** `scan-config.yaml` centralizes project settings, CI uploads SARIF alerts and scan metrics artifacts, and in this repository `bypass-detection.yml` warns when a commit message on `main` suggests skipped hooks and `pin-freshness.yml` reports outdated pins ([How it fits together](../ARCHITECTURE.md#one-settings-file), [pin freshness](../PIN-FRESHNESS.md)).
- **Research, Plan, and Deploy** are outside this repository's scope (this repository does not deploy applications or infrastructure, though `release.yml` publishes versioned releases of the scanning platform itself and `release-verify.yml` tests each published tag) ([maintainer release process](../MAINTAINERS.md#release-process)).

## Tool cards

- **Build (while you build):** local Git pre-commit and pre-push hooks routed through `hooks/dispatcher.sh` (using Lefthook by default or pre-commit as an alternative) plus Claude Code `PostToolUse` and `Stop` hooks scan edits, staged changes, and pushed commits before code leaves the machine; the Git hooks block on findings or incomplete scans by default, while the in-session secret check is skipped if Trivy is not installed ([README](../../README.md#when-the-checks-run), [Local checks, one by one](../HOOK-REFERENCE.md#exit-code-contract), [Check edits in Claude Code](../../templates/claude/README.md#how-it-works)).
- **Test (CI gate):** `reusable-scan.yml` (Terraform with Trivy, Checkov, TFLint, and optional Snyk) and `code-security-scan.yml` (C# and TypeScript with Semgrep plus Trivy secrets) read their scan policy from the trusted base commit, upload SARIF for each tool except TFLint and fail the check on blocking findings; suppressions, baselines and the PR comment belong to the Terraform workflow ([Workflow inputs and outputs](../REUSABLE-WORKFLOWS.md#choose-a-workflow), [security model](../SECURITY-MODEL.md)).
- **Fix loop (Build and Test, opt-in):** the fix loop (`autonomous-fix.yml`) is off by default until a trusted maintainer sets `fix_loop.enabled: true` on the base branch, provisions secrets, and either a trusted review on a non-fork PR labelled `ai-autofix` or a manual dispatch (no label needed) starts it; separate jobs handle base-config reading (`config`), read-only patch generation with secret scanning (`analyze`), unsecretized build checks (`verify`), and gated tree checks plus push (`apply-and-push`), routing caps, gated paths, or failures to `needs-human-review` ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow), [security model](../SECURITY-MODEL.md#3-the-job-split-autonomous-fixyml)).
