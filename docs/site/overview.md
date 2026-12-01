# Overview

Terraform, C#/.NET, TypeScript/JavaScript and SQL repositories can need several scanners, locally and on pull requests ([README](../../README.md#auto-code-scanning)).
The problem applies to code written by people and AI agents ([README](../../README.md#auto-code-scanning)).
The intended user is a repository team that wants one check configuration ([setup guide](../SETUP-GUIDE.md#getting-started)).

This repository supplies local Git hooks, Claude Code edit hooks and reusable GitHub Actions workflows ([README](../../README.md#what-it-enforces)).
It runs Trivy, Checkov, TFLint, Gitleaks and Semgrep, plus language tools ([common prerequisites](../PREREQUISITES.md#tools-every-repository-needs), [prerequisites by repository type](../PREREQUISITES.md#tools-by-repository-type)).
The consumer repository records enabled languages, tools, suppressions and fix-loop settings in `scan-config.yaml` ([architecture](../ARCHITECTURE.md#3-the-seam-scan-configyaml)).
Consumers reference hosted reusable workflows at a pinned revision and vendor the release's hooks, schemas and shared scripts ([README](../../README.md#your-repository-and-the-platform)).

The always-on scanning layer can block a commit, push or CI check when it finds a blocking result or cannot complete a scan ([hook contract](../HOOK-REFERENCE.md#exit-code-contract)).
An optional, label-gated fix loop prepares, verifies and publishes an AI patch in separate jobs ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
People still choose the tier and runner, approve policy and workflow adoption in two pull requests, configure branch protection, approve suppressions, and decide whether to enable or trigger the fix loop ([setup guide](../SETUP-GUIDE.md#2-choose-a-tier-and-runner), [adoption playbook](../ADOPTION-PLAYBOOK.md), [suppression governance](../SUPPRESSION-GOVERNANCE.md), [fix loop](../FIX-LOOP.md#4-enable-it-checklist)).

In the stated lifecycle, this repository covers **Build, Test, Harden and Release**: local checks act while code is built, CI scans and tests changes, security controls harden the delivery path, and release-please creates versioned releases that consumers pin ([developer workflow](../DEVELOPER-WORKFLOW.md), [CI workflow](../../.github/workflows/ci.yml), [security model](../SECURITY-MODEL.md), [maintainer release process](../MAINTAINERS.md#release-process)).
