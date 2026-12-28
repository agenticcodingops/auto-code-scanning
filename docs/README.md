# Documentation

Find your task below. New here? Start with the [project overview](../README.md): what the
platform does, what it does not cover, and a first scan that needs one file.

## Start scanning

- [Add one file](../README.md#start-here-add-one-file): the first pull request scan, with nothing
  to install.
- [Use only the pull request check](CI-ONLY.md): from the first result to a check that must pass
  before a merge.
- [Quick start](QUICK-START-5MIN.md): the shortest path to scans on your own computer at every
  commit and push.
- [Prerequisites](PREREQUISITES.md): which tools you need, by type of repository, and why.
- [Getting started](SETUP-GUIDE.md): the full setup guide, with every step and option.
- [Examples](../examples/): the files of a finished setup, to compare with your own.

## Solve a problem

- [Troubleshooting](TROUBLESHOOTING.md): find the message you see, and its fix.
- [Handle a false positive](FALSE-POSITIVES.md): what to do when a finding is wrong, or you accept
  the risk.
- [Developer workflow](DEVELOPER-WORKFLOW.md): what happens at a commit and a push, and how to
  read the output.
- [Turn local scanning on and off](LOCAL-HOOKS-TOGGLE.md): pause the hooks without removing them.
- [Performance](PERFORMANCE-OPTIMIZATION.md): measure slow hooks and speed them up.

## Upgrade, change or remove

- [Upgrade to a newer release](UPGRADING.md): move every part to one new version.
- [Tier upgrade guide](TIER-UPGRADE-GUIDE.md): go from starter to standard to strict.
- [Version pinning](VERSION-PINNING.md): why to pin a commit, and the scanner versions in a
  release.
- [Bump the scan](BUMP-THE-SCAN.md): the long upgrade runbook for Terraform, with a record of every
  finding that changed.
- [Consumer migration](CONSUMER-MIGRATION.md): replace your own copied scan, and what each version
  3 release asks you to change.
- [Consumer operations](consumer-repo-setup-guide.md): require the checks, maintain them, and
  [uninstall](consumer-repo-setup-guide.md#uninstall).

## Adapt it to your repository

- [Application code scanning](APP-CODE-SCANNING.md): C#, TypeScript, JavaScript and SQL.
- [Multi-cloud configuration](MULTI-CLOUD.md): Terraform for AWS, Azure and Google Cloud.
- [Terraform module adoption](TERRAFORM-MODULE-ADOPTION.md): a repository that publishes a module.
- [Consumer acceptance tests](TESTING-GUIDE-CONSUMING-REPO.md): prove that an installation blocks
  what it should.
- [Adoption playbook](ADOPTION-PLAYBOOK.md): roll it out to a team, step by step.

## The optional AI fix loop

- [Fix loop](FIX-LOOP.md): how it proposes, verifies and pushes a small fix on a labelled pull
  request, and how to enable it.
- [Security model](SECURITY-MODEL.md): the threats, and the controls that enforce each boundary.
- [AI agent guide](AI-AGENT-GUIDE.md): how AI coding agents call the scanner and read its report.
- [Claude Code in-session bundle](../templates/claude/README.md): hooks that scan an agent's edits
  inside the session.

## Look something up

- [Architecture](ARCHITECTURE.md): how the parts fit together, with diagrams.
- [Hook reference](HOOK-REFERENCE.md): every hook, what it checks and its exit codes.
- [Reusable workflows](REUSABLE-WORKFLOWS.md): every input, output and permission.
- [Severity mapping](SEVERITY-MAPPING.md): what counts as CRITICAL, HIGH, MEDIUM or LOW, and what
  blocks.
- [Suppression governance](SUPPRESSION-GOVERNANCE.md): the exceptions file, field by field, and
  who approves an entry.
- [Pin freshness](PIN-FRESHNESS.md): the weekly report of pins that have a newer version.
- [Roadmap](ROADMAP.md): what each major version delivered, and possible future work.

## Maintain this project

- [Contributing](../CONTRIBUTING.md): how to set up a checkout, run the tests and open a
  pull request.
- [Maintainer guide](MAINTAINERS.md): how releases are cut and how to recover from a
  bad release.
- [Scanner maintenance](maintainers/SCANNER-MAINTENANCE.md): how to move a scanner to a new
  version.
- [Severity implementation](maintainers/SEVERITY-IMPLEMENTATION.md): where severities are
  normalised, and the differences between the scripts.
- [Pin inventory](maintainers/PIN-INVENTORY.md): every version pin in this repository
  and where it lives.
- [Mutation testing](maintainers/MUTATION-TESTING.md) and
  [Codex tasks](maintainers/CODEX-TASKS.md): two maintainer workflows.
- [Site facts and summaries](site/facts.md): sourced claims, status, install line, and
  SDLC-ordered diagrams prepared for agenticcodingops.com ([overview](site/overview.md),
  [how it works](site/how-it-works.md)).

## Historical material

The [archive](../archive/README.md) keeps early specifications, research and audits.
It is not maintained and may describe old behaviour.
