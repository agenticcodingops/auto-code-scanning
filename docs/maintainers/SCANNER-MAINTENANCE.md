# Scanner maintenance

This page is for maintainers of auto-code-scanning. It has the steps to move a scanner, or the
action that runs the fix loop, to a new version. The versions in use are in
[Choose and pin a version](../VERSION-PINNING.md#scanner-versions-in-the-terraform-scan), every place that
holds a pin is in the [pin inventory](PIN-INVENTORY.md), and the release steps are in the
[maintainer guide](../MAINTAINERS.md).

## Bump a scanner

Change it in one release:

1. Checkov: choose the `checkov-action` tag whose `action.yml` names the Checkov
   image you want, and pin that tag's commit SHA.
2. Trivy: change `TRIVY_VERSION` and `TRIVY_SHA256` together on every `Install Trivy` step in
   `.github/workflows/` (`grep -rl TRIVY_SHA256 .github/workflows` lists them;
   `tests/python/test_workflow_pins.py` fails if any pair differs), and the `trivy` entry in
   `scripts/scanner-downloads.json` in the same change: the test also requires the workflows'
   pair to match that lock's `linux-amd64` version and SHA-256, taken from the release's
   `trivy_<version>_checksums.txt`.
3. TFLint: change `tflint_version:`, and replace `checksums:` with the SHA-256 of
   `tflint_linux_amd64.zip` and `tflint_linux_arm64.zip` from that release's
   `checksums.txt`. Do this in every workflow that sets them
   (`grep -rl tflint_version .github/workflows` lists them; `copilot-setup-steps.yml` sets
   only the version). In the same change, update the `tflint` entry in
   `scripts/scanner-downloads.json`: the version, `checksum_source`, and every platform's URL
   and SHA-256. The local installer reads that lock.
4. Rulesets: change the `version` in every `configs/<cloud>/.tflint.hcl` that uses
   the plugin.
5. Snyk: change the version in `npm install -g snyk@<version>` in the optional
   `scan-snyk` job's `Install Snyk CLI` step in
   [reusable-scan.yml](../../.github/workflows/reusable-scan.yml) to the one
   `npm view snyk dist-tags.latest` reports, and update the
   table in [Choose and pin a version](../VERSION-PINNING.md#scanner-versions-in-the-terraform-scan). `tests/python/test_workflow_pins.py` fails if the version is not exact.

## Bump the claude-code-action pin

To move to a newer (or different) `claude-code-action` release, change it in every
place that names it together, in the same commit, then re-pin consumers to the new tag:

1. Update the `uses:` SHA, the trailing `# vX.Y.Z` comment and the header comment in
   `.github/workflows/autonomous-fix.yml`. Keep `--permission-mode acceptEdits` in that
   step's `claude_args`: from v1.0.276 the action starts a run with a prompt in auto mode,
   where a classifier decides the calls no rule covers.
2. Update `fix_loop.claude_code_action_ref` to the **same** 40-char SHA in
   `scan-config.yaml`, the three files under `templates/scan-config/`, both example
   configs and `FIX-LOOP.md`.
3. Run `git grep -n -e <old-sha> -e <old-version>` and update every hit except history
   (`CHANGELOG.md`, `MIGRATION-ANALYSIS.md`, `ROADMAP.md`). In the documentation, that
   is today `FIX-LOOP.md`, `SECURITY-MODEL.md`, `maintainers/PIN-INVENTORY.md` and this page.
4. With `pyyaml` and `jsonschema` installed, run
   `STRICT=1 python scripts/validate-scan-config.py <file>` on `scan-config.yaml` and on
   each file in `templates/scan-config/`. Each must print `VALID`. This rejects a non-SHA
   ref. The pre-commit hook checks only the root `scan-config.yaml`.
5. Merge the change under a `fix:` or `feat:` PR title, then merge the release PR that
   follows. Never tag by hand.
6. Consumers bump their workflow `uses:` pin to the commit of the new release tag.

When you bump, check the `@anthropic-ai/claude-agent-sdk` version locked in that action
release's `bun.lock`, and the Claude Code version that SDK release matches (the
`claudeCodeVersion` field in its package metadata on npm). It must be 1.0.93 or later.
The action's own version number does not tell you this.

## Where the claude-code-action pin lives

- The step `Run Claude Code (FIX-ONLY)` in the `analyze` job of
  [autonomous-fix.yml](../../.github/workflows/autonomous-fix.yml) decides which version runs. The header comment that
  starts with `claude-code-action is SHA-pinned` names the version.
- `fix_loop.claude_code_action_ref` repeats the pin in `scan-config.yaml`, in the three files under
  `templates/scan-config/`, in both example settings files and in `docs/FIX-LOOP.md`. Nothing reads this copy when the loop runs.
  Regression tests compare every copy with the workflow.
- `schemas/scan-config.schema.json` requires the form `^anthropics/claude-code-action@[0-9a-f]{40}$`, so
  `validate-scan-config` refuses a tag or `@main`. It needs PyYAML, `jsonschema` and the schema. If the schema is
  missing, the validator prints a warning and exits 0, unless `STRICT=1` is set. No CI workflow runs this validator directly.
- Because only the reusable workflow names the action, every repository that calls it gets the version of the release that
  it pins.
- The version in use, v1.0.148, locks `@anthropic-ai/claude-agent-sdk` 0.3.177 in its `bun.lock`. That SDK release matches
  Claude Code 2.1.177, which is later than the correction for CVE-2025-66032 in 1.0.93. The
  [security model](../SECURITY-MODEL.md) describes that flaw.

## Pins in this repository's workflows

- Every workflow in `.github/workflows/` pins the actions that it uses by SHA, with the version in a comment.
- `semgrep.yml` runs its container image by digest, with the version and the date in a comment. Dependabot does
  not update a workflow's container image, so renew the digest yourself.
- `claude.yml` and `semgrep.yml` did not follow this rule up to v2.3.2.
- `tests/python/test_workflow_pins.py` refuses an action without a SHA, an image without a digest and a Snyk install
  without an exact version.
- `reusable-scan-self-test.yml` runs the Terraform scan, and fails if a scanner wrote no report or TFLint reported an error.
  `ci.yml` calls it on every push to `main` and on every pull request that changes more than documentation. The
  `CI required` check fails with it.

## Pins that release-please moves

- The shipped templates and the default inputs of the reusable workflows use release tags, on lines with the
  `x-release-please-version` marker. release-please moves them at each release. The shipped templates are the
  workflow files, the fix loop file and the six pre-commit files.
- `scripts/scanner-downloads.json` locks each scanner download: an exact release address and a SHA-256 for each platform.
  The installer checks the digest before it reads the archive, and copies only the expected program. Compare a new
  digest with the publisher's own list before you change the lock.
