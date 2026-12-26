# Version Pinning Guide

How to manage versions of auto-code-scanning in your repository.

The current release is **`v3.1.7`**. <!-- x-release-please-version -->

> **On a release before `v2.1.0`?** Your Terraform scan (`reusable-scan.yml`) did not run Checkov, and TFLint
> linted at most one directory. Read
> [Upgrading from a Release Before 2.1.0](#upgrading-from-a-release-before-210) before you
> bump.

Releases after `v2.1.0` are cut by release-please (see "Release Process" in
[CONTRIBUTING.md](../CONTRIBUTING.md)). Each one has a GitHub Release with its notes, a
`CHANGELOG.md` entry, and a **Release Verification** run on its tag whose logs and job
summaries record the exact scanner and ruleset versions it installs. `version.txt` at the
root of each release holds its version.

## Release-managed references and verified downloads

Shipped templates and reusable workflow defaults use release tags with
release-please version markers. Release automation updates the executable tag
at each release. Adopters should replace the tag with the full 40-character commit
that release tag points to, as described below, and pass the same commit as
`scanning-repo-ref` or `scanning_repo_ref`. Review and update these pins together
when upgrading.

Direct scanner downloads are locked in `scripts/scanner-downloads.json` with an
exact release URL and a committed SHA-256 checksum for each supported platform.
The installer validates the digest before reading the archive, and copies only
the expected executable. Verify new hashes against the publisher's checksum
source before updating this lock.

## Pin to a Release Tag — Never `@main`

> **MANDATORY.** Consumers **MUST** pin every reference to this repo to a release
> tag (e.g. `@v3.1.7`) or a full 40-character commit SHA. **Never** reference <!-- x-release-please-version -->
> `@main`. This applies to **both**:
>
> - pre-commit `rev:` in `.pre-commit-config.yaml`, and
> - the reusable workflow `uses:` references in `.github/workflows/`
>   (`code-security-scan.yml`, `autonomous-fix.yml`, `reusable-scan.yml`).
>
> `@main` is a moving target: it can change hook behavior, exit-code semantics, or
> the fix-loop privilege boundary under you without warning. A pinned tag/SHA is
> the only reproducible, reviewable reference.

There is **no floating major tag** such as `v3`: every tag names one exact release
(`vX.Y.Z`). The recommended order is:

1. Choose a release from the [releases page](https://github.com/agenticcodingops/auto-code-scanning/releases)
   and read its notes.
2. Resolve that tag to its commit SHA (below) and pin the SHA, with the tag in a comment.
3. To move to a newer release later, follow [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md).

## Pin the Commit a Release Tag Points To

Pin the commit a release tag points to, and name the version in a comment. Pass the same
commit as `scanning-repo-ref`, so the configs match the workflow:

```yaml
jobs:
  iac:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # vX.Y.Z
    with:
      cloud-provider: aws
      scanning-repo-ref: <commit-sha>
```

`reusable-scan.yml` reads configuration from the reviewed platform repository,
`agenticcodingops/auto-code-scanning`, by default. No same-owner copy is required.
Set `scanning-repo-ref` to the same full commit SHA as the workflow pin. A reviewed
mirror needs an explicit `scanning-repository` input and must contain that commit.
Require setup and scanner jobs as well as aggregation; incomplete scans block.
See [workflow configuration sources](REUSABLE-WORKFLOWS.md#configs-come-from-the-reviewed-platform-revision).

Find the commit with `^{commit}`, which peels a tag to the commit it points to:

```bash
# In a clone of this repository
git fetch --tags origin
git rev-parse 'vX.Y.Z^{commit}'

# Without a clone: an annotated tag lists two lines; use the one ending in ^{}
git ls-remote https://github.com/agenticcodingops/auto-code-scanning 'refs/tags/vX.Y.Z*'
```

This works for both kinds of tag here. The tags up to `v2.1.0` were made by hand and are
**annotated**: for them, `git rev-parse vX.Y.Z` without `^{commit}` returns the SHA of the
tag object, which is not a commit and not a valid pin. The tags release-please creates
are **lightweight**, and point straight at the commit.

## Calling a fork or mirror

Call `agenticcodingops/auto-code-scanning` directly; you do not need a copy. If your
organisation requires a fork or a reviewed mirror, know that the `uses:` line only
selects the **workflow file**. The configs and helper scripts that the workflow
downloads come from a separate input, which defaults to the upstream repository:

| Workflow | Input to set for a fork or mirror | What comes from it |
|---|---|---|
| `reusable-scan.yml` | `scanning-repository: <owner>/<repo>` (and `scanning-repo-ref`) | Cloud configs, policy overlay and helper scripts |
| `autonomous-fix.yml` | `scanning_repo: <owner>/<repo>` (and `scanning_repo_ref`) | The path-gate script `scripts/check-fix-allowlist.py` |
| `code-security-scan.yml` | none | Its helper is built into the workflow file itself |

If you change `uses:` to your fork but leave these inputs unset, the scan runs your
fork's workflow with **upstream** configs and scripts at `scanning-repo-ref`. The
mirror must contain the commit you pin, and the caller's token must be able to read
it. `pin-freshness.yml` has no repository input: it always checks out
its script from `agenticcodingops/auto-code-scanning`, so a caller that pins it to a
commit that exists only in a fork fails.

For the pre-commit runner, point the `repo:` of the auto-code-scanning entry at the mirror
for the commit-stage hooks only. The push transaction adapter recognises the upstream URL
and `repo: local` entries, not a mirror's URL (`platform_hook()` in
[pre-push.py](../hooks/pre-push.py)). A push hook listed under a mirror's URL gets no push
records and blocks the push. Vendor `hooks/` from the mirror commit you pin, and list each
push hook as a local entry that calls the dispatcher with the same hook ID:

```yaml
  - repo: local
    hooks:
      - id: checkov
        name: Checkov
        entry: hooks/dispatcher.sh checkov
        language: script
        pass_filenames: false
        stages: [pre-push]
```

Make this change after setup's verification, which expects the template's own entries. Then
run the [local transaction test](TESTING-GUIDE-CONSUMING-REPO.md#push-transaction-without-a-network-push).

## How Version Pinning Works

Consuming repos pin to a specific version via the `rev:` field in `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: v3.1.7    # Pinned to exact version — never @main  x-release-please-version
    hooks:
      - id: trivy-iac-critical
      - id: trivy-secrets
      - id: gitleaks
      # v2.0.0 app-code hooks (listing them here turns them on):
      - id: semgrep-csharp
      - id: semgrep-typescript
      - id: eslint
      - id: prettier
      - id: sqlfluff
      - id: validate-scan-config
```

The `rev:` field accepts:
- **Git tags** (recommended): `v2.0.0`, `v2.1.0`
- **Commit SHAs** (also acceptable): full 40-char SHA for exact reproducibility
- **Branch names** (`main`): **not allowed** — see the rule above

## SemVer Policy

This repository follows Semantic Versioning (SemVer):

| Change Type | Version Bump | Examples |
|-------------|-------------|---------|
| **Breaking** | Major (X.0.0) | Hook ID renamed, exit code semantics changed, removed hook |
| **Feature** | Minor (0.X.0) | New hook added, new script option, new config field |
| **Fix** | Patch (0.0.X) | Bug fix, config correction, documentation update |

> **Note on v2.0.0.** The 2.0.0 release adds the app-code hooks
> (`semgrep-csharp`, `semgrep-typescript`, `dotnet-format`, `dotnet-build`,
> `eslint`, `prettier`, `sqlfluff`, `validate-scan-config`), a second local runner
> (Lefthook, now the default), and the optional Layer-B agentic fix loop. These are
> additive — the existing Terraform hooks and their contracts are unchanged. The
> major bump reflects the platform's evolution from a Terraform-only scan POC into
> a reusable scan→fix platform (and the new `scan-config.yaml` /
> `scan-config.schema.json` becoming the configuration surface).

### What Constitutes a Breaking Change

- Renaming or removing a hook ID (hook IDs are stable contracts)
- Changing exit code meanings (e.g., exit 1 no longer means "findings")
- Removing a script or changing its required arguments
- Changing the structure of `.scanning/last-scan.json` in backward-incompatible ways
- Removing fields from `schemas/unified-results.schema.json`
- Backward-incompatible changes to `scan-config.yaml` / `scan-config.schema.json`
  (e.g. renaming `languages.*.build`, or `fix_loop` required fields)

### What Is NOT a Breaking Change

- Adding new hooks (consumers opt in through their hook manifest)
- Adding optional parameters to scripts
- Adding fields to JSON schemas (additive)
- Changing tool version minimums (documented in release notes)
- Internal refactoring of hook implementations
- Bumping the centralized `claude-code-action` SHA pin to a newer compatible
  version (documented in release notes)

## Upgrading Versions

To move a workflow caller to a new release, follow [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md).
It moves `uses:` and `scanning-repo-ref` together and records the failed checks before
and after.

### Upgrading from a Release Before 2.1.0

If you pin any release before `v2.1.0` (`v2.0.9` or earlier), `reusable-scan.yml` did not
scan the way its name suggests. The 2.1.0 entry of [CHANGELOG.md](../CHANGELOG.md)
records these failures under its **2.1.0** heading:

- **Checkov never ran.** It rejected the output list it was given, wrote no report, and
  `continue-on-error` kept the job green.
- **TFLint linted at most the scan root.** Every other directory failed to load its
  config, and those errors were dropped.
- **No Checkov finding could reach the pull request comment or the metrics.** The
  Aggregate step read Checkov's JSON at the wrong level.
- Every release before `v2.1.0` used Checkov 2.0.930 and the latest TFLint on each run.
  `v2.0.5` to `v2.0.9` installed Trivy 0.71.0. `v2.0.0` to `v2.0.4` set no Trivy version,
  so `trivy-action` fell back to its default, Trivy 0.65.0, which fails to install on the
  runner, and their TFLint job got no config (the 2.0.5 entry of
  [CHANGELOG.md](../CHANGELOG.md)).

So a passing scan on `v2.0.5` to `v2.0.9` shows only that Trivy found nothing at the
gated severities. On `v2.0.0` to `v2.0.4`, Trivy did not scan at all, so a passing scan
shows nothing. When you move to `v2.1.0` or later:

- Expect findings the scan never showed: TFLint warnings and Checkov failed checks in the
  pull request comment, and Checkov alerts in code scanning (the **2.1.0** entry in
  [CHANGELOG.md](../CHANGELOG.md)).
- In the current workflow, Checkov findings without a severity count as HIGH, and a
  TFLint rule at `error` level also counts as HIGH. Active HIGH findings block when
  `fail-on-findings` is true. See the `Parse Checkov findings` block,
  `normalize_severity` and `FAIL_ON_FINDINGS` as used in
  [aggregate_scan.py](../scripts/aggregate_scan.py). The **2.1.0** changelog entry
  describes the older MEDIUM default for Checkov.
- Checkov uses the platform's `configs/<cloud>/.checkov.yaml` as its base config; the
  `setup` job's `Validate Checkov consumer settings` step in
  [reusable-scan.yml](../.github/workflows/reusable-scan.yml) applies the supported
  consumer inputs. See
  [scanner configuration](REUSABLE-WORKFLOWS.md#scanner-configuration).
- Set `scanning-repo-ref` to the same commit as `uses:`. Unset, it takes
  `on.workflow_call.inputs.scanning-repo-ref.default` in the pinned
  [reusable-scan.yml](../.github/workflows/reusable-scan.yml). Starting with
  **v2.3.4**, each release defaults to its own tag (the **2.3.4** entry in
  [CHANGELOG.md](../CHANGELOG.md)). Earlier releases default to `v1.0.0`, which is
  not a tag. A commit pin therefore needs an explicit value whenever the configs
  at the tag and at the commit differ.

Follow [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md) for the upgrade.

### Automatic Update

Do not use `pre-commit autoupdate` for the auto-code-scanning entry: it changes only the
`rev:` line, not the vendored hooks, scripts, schemas or workflow pins, and plain
`autoupdate` writes a tag name where the guides require a full SHA. For other hook
repositories, `pre-commit autoupdate --freeze --repo <url>` writes the newest tag's
commit SHA with a `# frozen: vX.Y.Z` comment. For the platform itself, resolve the
target release's full SHA and follow
[the coordinated upgrade](SETUP-GUIDE.md#10-upgrade-between-releases).

### Manual Update

Edit `.pre-commit-config.yaml` directly:

```yaml
repos:
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: <full commit SHA of vX.Y.Z>    # vX.Y.Z, the release you are moving to
```

Resolve the SHA as in [Pin the commit a release tag points to](#pin-the-commit-a-release-tag-points-to).

### Verify After Upgrade

```bash
# Run all hooks to verify compatibility
pre-commit run --all-files

# Clear cache if hooks behave unexpectedly
pre-commit clean
pre-commit install --hook-type pre-commit
```

Install any other configured non-push hook types explicitly. Leave the push
transaction adapter installed by setup in place; default hook-type settings can
otherwise move it into legacy hook wiring.

Commit-stage security hooks still select the Git index; stage a real test change
and make a scanned commit. Preserve the setup-installed push transaction adapter:
`pre-commit install --hook-type pre-push` alone cannot replace it. Verify push
objects with the [local transaction test](TESTING-GUIDE-CONSUMING-REPO.md#push-transaction-without-a-network-push).

## CI/CD Workflow Pinning

The reusable GitHub Actions workflows are pinned the same way, with `@<tag>` (or a
full SHA) — **never `@main`**. Put each call in its own caller workflow file; two calls
from one caller workflow share a concurrency group (see
[REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md#concurrency)). The examples call
the published platform (`agenticcodingops`). For a fork or mirror, see
[Calling a fork or mirror](#calling-a-fork-or-mirror). See also
[Pin the Commit a Release Tag Points To](#pin-the-commit-a-release-tag-points-to).

```yaml
# .github/workflows/code-security-scan.yml: application code
permissions:
  contents: read
  actions: read
  security-events: write
  pull-requests: write
jobs:
  code-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/code-security-scan.yml@v3.1.7 # x-release-please-version
```

```yaml
# .github/workflows/terraform-scan.yml: Terraform
jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.1.7 # x-release-please-version
    with:
      cloud-provider: aws
      scanning-repo-ref: v3.1.7 # x-release-please-version
```

```yaml
# .github/workflows/autonomous-fix.yml: optional fix loop (Layer B)
jobs:
  fix:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/autonomous-fix.yml@<commit-sha> # v3.1.7 x-release-please-version
    with:
      pr_number: ${{ github.event.pull_request.number || github.event.inputs.pr_number }}
      # scanning_repo: <owner>/<repo>   # only for a fork or mirror; defaults to upstream
      scanning_repo_ref: <commit-sha> # v3.1.7 x-release-please-version
    secrets:
      AUTOFIX_TOKEN: ${{ secrets.AUTOFIX_TOKEN }}
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

The app-code caller's explicit permission ceiling must include `actions: read`,
including in public repositories and intermediate reusable workflows, even with
`upload-sarif: false`. Its upload jobs request it unconditionally; private
repositories also need it for the SARIF upload API to read workflow-run metadata.

These excerpts leave out triggers; the Terraform and fix-loop excerpts also
leave out permissions. See
[REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md) for every input and the permissions each
call needs.

The fix loop is the one call that pushes to your repository, so pin the commit and pass
only `AUTOFIX_TOKEN`, `ANTHROPIC_API_KEY` and `CLAUDE_CODE_OAUTH_TOKEN`, declared under
`on.workflow_call.secrets` in
[autonomous-fix.yml](../.github/workflows/autonomous-fix.yml), as the shipped `templates/fix-loop/autonomous-fix.yml` now does. Its copies from releases up to
and including v2.3.4 say `secrets: inherit`; replace that. Never use `secrets: inherit`
there: it hands the called workflow every secret of your repository
and organisation. See [step 4 of CONSUMER-MIGRATION.md](CONSUMER-MIGRATION.md#4-pin-the-callers-and-grant-their-permissions).

The shipped caller templates (`templates/workflows/`, `templates/fix-loop/`) pin the release
they ship in, and release-please moves those pins at each release, as it does the pins in
these docs. `setup-scan-fix` copies them unchanged. Releases up to and including v2.3.1
shipped `@v2.0.0` in all of them: if you copied one of those, move the pins to the current
release.

The pre-commit templates follow the same rule. All six,
`templates/{starter,standard,strict,aws,azure,gcp}/pre-commit-config.yaml`, pin this
repository at the release they ship in. Releases up to and including v2.3.1 pinned
`rev: v1.0.0`, a tag that does not exist. With `--hooks-runner pre-commit`,
`setup-scan-fix` copies `templates/<tier>/pre-commit-config.yaml` to
`.pre-commit-config.yaml` when that file does not exist yet
(the `pc_src`/`pc_dst` branch in `main()` in
[setup-scan-fix.py](../scripts/setup-scan-fix.py), and the `$pcSrc`/`$pcDest` branch in
[setup-scan-fix.ps1](../scripts/setup-scan-fix.ps1)), and
[Getting started](SETUP-GUIDE.md) now uses the platform setup command. If you copied
a template from one of those releases, change `rev:` to the current release before your
first commit or `pre-commit run`, because until then pre-commit cannot fetch the hooks.

Dependabot can update the `uses:` line of a reusable workflow
([GitHub Docs](https://docs.github.com/en/code-security/dependabot/working-with-dependabot/keeping-your-actions-up-to-date-with-dependabot)),
but `scanning-repo-ref` and `scanning_repo_ref` are ordinary inputs: move them yourself,
as in [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md).

## Scanner Versions in the Terraform Scan

`reusable-scan.yml` installs exact versions of Checkov, Trivy and TFLint, so every
consumer that pins a release scans with the same tools and rules. The optional Snyk job
installs an exact CLI version too (up to and including v2.3.2 it installed the latest).
Pass the same commit as
`scanning-repo-ref`, because the TFLint rulesets come from the configs checked out
at that ref.

| Scanner | Version | Where it is pinned |
|---|---|---|
| Checkov | 3.4.5 | the `bridgecrewio/checkov-action` SHA (v12.3141.0): the action's `action.yml` names the image `ghcr.io/bridgecrewio/checkov:3.4.5` |
| Trivy | 0.76.2 | `TRIVY_VERSION` and `TRIVY_SHA256` on the `Install Trivy` step, which downloads the GitHub release and verifies its checksum; the four `aquasecurity/trivy-action` steps set `skip-setup-trivy` |
| TFLint | 0.66.0 | `tflint_version:` and `checksums:` on `terraform-linters/setup-tflint` |
| TFLint rulesets | terraform 0.17.0, azurerm 0.33.0, aws 0.50.0, google 0.41.0 | the `plugin` blocks in `configs/<cloud>/.tflint.hcl` |
| Snyk CLI (optional job) | 1.1308.4 | `npm install -g snyk@1.1308.4` in the `scan-snyk` job's `Install Snyk CLI` step in [reusable-scan.yml](../.github/workflows/reusable-scan.yml) |

Every run logs the Checkov, Trivy and TFLint versions it used: the Checkov step's image
tag and banner, the `Show Trivy version` step, and the `Show TFLint version` step, which
lists each ruleset. Some inputs still move without a pin. Trivy downloads its
misconfiguration checks bundle at run time, and `Show Trivy version` logs that bundle's
digest. When `enable-snyk` is `true`, the Snyk job installs the `snyk` package at the
exact version above in the `scan-snyk` job's `Install Snyk CLI` step in
[reusable-scan.yml](../.github/workflows/reusable-scan.yml), but npm still resolves
that package's own dependencies at run time, and no step logs the version it installed.

To bump a scanner, change it in one release:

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
   [reusable-scan.yml](../.github/workflows/reusable-scan.yml) to the one
   `npm view snyk dist-tags.latest` reports, and update the
   table. `tests/python/test_workflow_pins.py` fails if the version is not exact.

`.github/workflows/reusable-scan-self-test.yml` runs the scan, and fails if a scanner wrote
no report or TFLint reported an error. `ci.yml` calls it on every push to `main` and on every
pull request that changes more than documentation, and the `CI required` check fails with it.

`scan-config.yaml` carries no tool versions. The local hooks run whichever version
of each tool is on `PATH`, except ESLint and Prettier: by default they run only the external
binaries that `SCAN_ESLINT_BIN` and `SCAN_PRETTIER_BIN` name.

## The Centralized `claude-code-action` Pin (Layer B)

The agentic fix loop calls Anthropic's `claude-code-action`. That action is
**SHA-pinned, centrally**, so all consumers inherit a single safe version:

- **Pin**: `anthropics/claude-code-action@d5726de019ec4498aa667642bc3a80fca83aa102` (**v1.0.148**)
- **Why this version is safe**: CVE-2025-66032 / GHSA-xq4m-mc3c-vvg3 is a flaw in the
  Claude Code CLI (npm `@anthropic-ai/claude-code`, fixed in 1.0.93), not in
  `claude-code-action`. The two version numbers are unrelated. The pinned action,
  v1.0.148, locks `@anthropic-ai/claude-agent-sdk` 0.3.177 in its `bun.lock`, and that
  SDK release matches Claude Code 2.1.177, well past the fix.

The SHA is set in the `analyze` job's `Run Claude Code (FIX-ONLY)` step in
[autonomous-fix.yml](../.github/workflows/autonomous-fix.yml), the source of truth.
The header comment beginning `claude-code-action is SHA-pinned` names the version.
It is mirrored as
`fix_loop.claude_code_action_ref` in `scan-config.yaml` and in
`templates/scan-config/starter.yaml`, `standard.yaml` and `strict.yaml`, which
`setup-scan-fix` copies into a new adopter's `scan-config.yaml`, and in both example configs
and `FIX-LOOP.md`. Regression tests check all of these mirrors against the workflow
`uses:` pin. Nothing reads the mirror at run time; the schema requires it when the
loop is enabled and checks its format.

The config **schema enforces a SHA pin**: `schemas/scan-config.schema.json`
constrains `claude_code_action_ref` to the pattern
`^anthropics/claude-code-action@[0-9a-f]{40}$`, so `validate-scan-config` rejects a
tag-only or `@main` ref when it can run the check. PyYAML and `jsonschema` must be
installed, and the validator must find `schemas/scan-config.schema.json`.
`setup-scan-fix` vendors `schemas/` with the validator, so an adopter gets the schema at
the path the validator expects. If the schema is later removed, the validator prints a
warning and exits 0 unless `STRICT=1` is set, which turns the skip into a failure
(the `schema_path is None` branch in `main()` in
[validate-scan-config.py](../scripts/validate-scan-config.py)). No CI workflow runs it directly.

Because the action is referenced only from the reusable workflow, every consumer gets
the action version of the platform release it pins. There is nothing for the consumer
to pin, and editing `fix_loop.claude_code_action_ref` in a consumer's `scan-config.yaml`
does not change the action that runs.

### Bumping the `claude-code-action` Pin Deliberately

To move to a newer (or different) `claude-code-action` release, change it in every
place listed above together, in the same commit, then re-pin consumers to the new tag:

1. Update the `uses:` SHA, the trailing `# vX.Y.Z` comment and the header comment in
   `.github/workflows/autonomous-fix.yml`. Keep `--permission-mode acceptEdits` in that
   step's `claude_args`: from v1.0.276 the action starts a run with a prompt in auto mode,
   where a classifier decides the calls no rule covers.
2. Update `fix_loop.claude_code_action_ref` to the **same** 40-char SHA in
   `scan-config.yaml`, the three files under `templates/scan-config/`, both example
   configs and `FIX-LOOP.md`.
3. Run `git grep -n -e <old-sha> -e <old-version>` and update every hit except history
   (`CHANGELOG.md`, `MIGRATION-ANALYSIS.md`, `ROADMAP.md`). Today that also covers this
   page, `FIX-LOOP.md`, `consumer-repo-setup-guide.md`, `ADOPTION-PLAYBOOK.md`,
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

## Third-Party Action Pinning (This Repo)

Every workflow in `.github/workflows/` SHA-pins the third-party actions it uses, with a
trailing `# vX.Y.Z` comment for readability, and `semgrep.yml` runs its container image by
digest (`semgrep/semgrep@sha256:...`, with the version and the date it was resolved in a
comment; Dependabot does not update a workflow's container image, so renew it
deliberately). For example, the reusable workflows use
`actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`, and
`autonomous-fix.yml` uses `anthropics/claude-code-action@d5726de... # v1.0.148`. SHA pins
protect against a tag being moved to malicious code. `claude.yml` and `semgrep.yml` were
the two exceptions through v2.3.2. A test (`tests/python/test_workflow_pins.py`) refuses
an unpinned action, an image without a digest and an unpinned Snyk install. Apply the same
discipline in your own workflows when you copy the caller templates.

## Recommended Practices

1. **Pin to exact versions in production**: Use `v3.1.7` (or a full SHA), never `main` <!-- x-release-please-version -->
2. **Pin pre-commit `rev:` AND workflow `uses:` together**: keep both at the same tag
3. **Review release notes before upgrading**: Check for breaking changes
4. **Test after upgrading**: Run `pre-commit run --all-files` to verify
5. **Upgrade regularly**: Stay within 1-2 minor versions of latest for security patches
6. **Use the same version in pre-commit and CI**: Avoid drift between local and CI scanning
7. **Keep the `claude-code-action` pin and `fix_loop.claude_code_action_ref` in sync**: see above

## Checking Current Version

```bash
# See what version is pinned
grep "rev:" .pre-commit-config.yaml

# See available versions
git ls-remote --tags https://github.com/agenticcodingops/auto-code-scanning

# See which release a checkout of this repository is
cat version.txt
```

## Rollback

To roll back a workflow caller, move every pin you changed back to the previous commit, as
in the Rollback section of [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md#rollback). Revert the bump
commit only if it changed nothing but pins: after a squash merge it also undoes the
Terraform fixes made in the same pull request.

If a pre-commit upgrade causes issues:

1. Revert the `rev:` in `.pre-commit-config.yaml` to the previous version, and restore the
   vendored `hooks/`, `schemas/`, shared `scripts/` and `.scanning/configs/` from that same
   release. Push hooks run from the vendored `hooks/`, so reverting only `rev:` leaves them
   on the newer release.
2. Clear the pre-commit cache:
   ```bash
   pre-commit clean
   pre-commit install --hook-type pre-commit
   ```
3. Verify the hooks as in [Verify After Upgrade](#verify-after-upgrade), including a scanned
   commit and the push transaction test.

## Repository pin inventory

The inventory of every version this repository pins, its drift notes, the Dependabot
coverage and the weekly freshness job are maintainer material. They moved to
[maintainers/PIN-INVENTORY.md](maintainers/PIN-INVENTORY.md).
