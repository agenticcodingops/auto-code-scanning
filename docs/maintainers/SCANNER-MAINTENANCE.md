# Scanner maintenance

This page is for maintainers of auto-code-scanning. It has the steps to move a scanner, or the
action that runs the fix loop, to a new version. The versions in use are in
[version pinning](../VERSION-PINNING.md#scanner-versions-in-the-terraform-scan), every place that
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
   table in [version pinning](../VERSION-PINNING.md#scanner-versions-in-the-terraform-scan). `tests/python/test_workflow_pins.py` fails if the version is not exact.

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
   (`CHANGELOG.md`, `MIGRATION-ANALYSIS.md`, `ROADMAP.md`). Today that also covers
   `VERSION-PINNING.md`, `FIX-LOOP.md`, `consumer-repo-setup-guide.md`, `ADOPTION-PLAYBOOK.md`,
   `AI-AGENT-GUIDE.md`, `SECURITY-MODEL.md` and `TESTING-GUIDE-CONSUMING-REPO.md`.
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
