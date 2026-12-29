# Documentation

The pages are in the order of the work. If you are new, start with the first one: it adds a scan to your pull requests with one
file, and you install nothing.

## Start here

1. [Add one file](../README.md#start-here-add-one-file): scan your pull requests on GitHub.
2. [Make the check required](CI-ONLY.md): read the first result, deal with the findings, and stop a merge when the check is red.

You can stop there. Everything below is optional.

## On your own computer

3. [Scan on your own computer](QUICK-START-5MIN.md): the shortest way to checks at every commit and push.
4. [Tools to install first](PREREQUISITES.md): what you need for each type of repository, and why.
5. [Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md): prove that it blocks what it should.
6. [Complete set-up](SETUP-GUIDE.md): every step and every option.

## Fit it to your code

- [Scan a Terraform module](TERRAFORM-MODULE-ADOPTION.md): a repository that publishes a module.
- [Scan application code](APP-CODE-SCANNING.md): C#, TypeScript, JavaScript and SQL.
- [Settings for each cloud](MULTI-CLOUD.md): AWS, Azure and Google Cloud.
- [Example: Terraform repository](../examples/terraform-repo/README.md) and
  [Example: application repository](../examples/app-repo/README.md): the files of a finished set-up.

## Day to day

- [Work with the checks every day](DEVELOPER-WORKFLOW.md): what happens at a commit and at a push, and how to read the messages.
- [Handle a false positive](FALSE-POSITIVES.md): what to do when a finding is wrong, or you accept the risk.
- [Approve an exception](SUPPRESSION-GOVERNANCE.md): the exceptions file, field by field, and who approves an entry.

## Get help

- [Fix a scanning problem](TROUBLESHOOTING.md): find the message that you see, and what to do.
- [Pause the local checks](LOCAL-HOOKS-TOGGLE.md): turn them off for a time without removing them.
- [Make slow checks faster](PERFORMANCE-OPTIMIZATION.md): measure the hooks and find the cause.

## Look after it

- [Look after the set-up](consumer-repo-setup-guide.md): protect the main branch, regular tasks, and
  [how to remove it](consumer-repo-setup-guide.md#uninstall).
- [Move to a stricter tier](TIER-UPGRADE-GUIDE.md): go from starter to standard, and then to strict.
- [Roll out to a team](ADOPTION-PLAYBOOK.md): one repository first, then the others.

## Upgrade

- [Upgrade to a newer release](UPGRADING.md): move every part to one new version.
- [Compare results after an upgrade](BUMP-THE-SCAN.md): for Terraform, with a record of every finding that changed.
- [Choose and pin a version](VERSION-PINNING.md): why to pin a commit, and which scanner versions a release has.
- [Migrate an existing scan](CONSUMER-MIGRATION.md): replace your own copied scan, and notes for older versions.

## Use it with coding agents

These parts are optional.

- [Check edits in Claude Code](../templates/claude/README.md): scan each file that the agent changes.
- [Use the checks with a coding agent](AI-AGENT-GUIDE.md): how an agent starts the scanner and reads its report.
- [Security model](SECURITY-MODEL.md): what could go wrong with the fix loop, and what prevents it.
- [Let an agent propose a fix](FIX-LOOP.md): turn the fix loop on for a pull request.

## Look something up

- [Workflow inputs and outputs](REUSABLE-WORKFLOWS.md): every input, output, secret and permission.
- [Local checks, one by one](HOOK-REFERENCE.md): what each hook checks, and its exit codes.
- [Severity levels](SEVERITY-MAPPING.md): what blocks, and what counts as CRITICAL, HIGH, MEDIUM or LOW.
- [How it fits together](ARCHITECTURE.md): the platform in pictures.
- [Pin freshness](PIN-FRESHNESS.md): the weekly report on pinned versions that have a newer one.
- [Roadmap](ROADMAP.md): what each major version brought, and what may come later.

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
