# Choose and pin a version

This page says which version to use, how to name it in your files, and how to go back to an older one. To move a
repository to a newer release, follow [Upgrade to a newer release](UPGRADING.md).

The current release is `v3.1.7`. <!-- x-release-please-version -->

Use the newest release, and pin its full commit SHA in every file that refers to this platform. Never use `@main`: it can
change without warning, and with it what blocks and what the fix loop may do. If you use a release before
`v2.1.0`, read [the warning about those releases](#upgrading-from-a-release-before-210) first.

## Choose a release

Choose a release from the [releases page](https://github.com/agenticcodingops/auto-code-scanning/releases), and read its
notes. Each release has an exact number, such as `vX.Y.Z`. There is no tag such as `v3` that moves with new releases.

Each release after `v2.1.0` has notes, an entry in the `CHANGELOG.md`, and a run of the workflow **Release Verification** on its tag. The log of that
run shows the exact versions of the scanners and rules that the release installs.

## Find the commit of a release
<a id="pin-the-commit-a-release-tag-points-to"></a>

```bash
# Without a clone: if a tag has two lines, use the one that ends in ^{}
git ls-remote https://github.com/agenticcodingops/auto-code-scanning 'refs/tags/vX.Y.Z*'

# In a clone of this repository
git fetch --tags origin
git rev-parse 'vX.Y.Z^{commit}'
```

Keep `^{commit}`. The tags up to `v2.1.0` are annotated: they are objects of their own that point to a commit. Without `^{commit}`, Git gives you the
SHA of the tag, which you cannot pin. Later tags point directly to the commit.

## Pin the workflow files

Name the commit after `@`, and the version in a comment. For the Terraform scan, give the same commit to
`scanning-repo-ref`, so that the settings match the workflow:

```yaml
jobs:
  iac:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # vX.Y.Z
    with:
      cloud-provider: aws
      scanning-repo-ref: <commit-sha>
```

Three rules apply to every workflow file:

- Put each call to the platform in a workflow file of its own. Two calls from one file are in the same
  [concurrency group](REUSABLE-WORKFLOWS.md#concurrency), so one can cancel the other.
- Give the application code scan `actions: read`, also in a public repository, in a shared workflow between yours and ours, and
  with `upload-sarif: false`. Its upload jobs always ask for it.
- Never write `secrets: inherit` for the fix loop. It gives the called workflow every secret of your repository
  and organisation. Pass only the three secrets in the example below.

The examples show the release tag. Replace it with the commit. They leave out the triggers, and the Terraform and fix loop examples
also leave out the permissions: see [Workflow inputs and outputs](REUSABLE-WORKFLOWS.md).

Application code:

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

Terraform:

```yaml
# .github/workflows/terraform-scan.yml: Terraform
jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.1.7 # x-release-please-version
    with:
      cloud-provider: aws
      scanning-repo-ref: v3.1.7 # x-release-please-version
```

The fix loop, if you use it. It can push to your repository, so always pin the commit here:

```yaml
# .github/workflows/autonomous-fix.yml: optional fix loop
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

Set-up copies the shipped workflow files, and they pin the release that they come from. Check two old mistakes:

- Files from release `v2.3.1` or earlier say `@v2.0.0`. Move them to the current release.
- The fix loop file from release `v2.3.4` or earlier says `secrets: inherit`. Replace that line with the three secrets.
  See [Migrate an existing scan](CONSUMER-MIGRATION.md#4-pin-the-callers-and-grant-their-permissions).

Dependabot can update the `uses:` line
([GitHub Docs](https://docs.github.com/en/code-security/dependabot/working-with-dependabot/keeping-your-actions-up-to-date-with-dependabot)).
It does not change `scanning-repo-ref` or `scanning_repo_ref`. Move those yourself, in the same pull request.

## Pin the pre-commit file

Skip this section if you use Lefthook. Its hooks run from the copied files, so nothing in `lefthook.yml` names a version.

The pre-commit template names the release tag in `rev:`. After set-up has checked your files, replace the tag with the commit:

```yaml
repos:
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: v3.1.7    # x-release-please-version
    hooks:
      - id: trivy-iac-critical
      - id: trivy-secrets
      - id: gitleaks
      # hooks for application code (listing them here turns them on):
      - id: semgrep-csharp
      - id: semgrep-typescript
      - id: eslint
      - id: prettier
      - id: sqlfluff
      - id: validate-scan-config
```

`rev:` accepts a full commit SHA, which we recommend, or the exact tag of a release. Never use a branch name such as `main`.

Do not use `pre-commit autoupdate` for this entry. It changes only `rev:`, not the copied hooks, scripts, schemas and
workflow files, and it writes a tag. For the hooks of other repositories,
`pre-commit autoupdate --freeze --repo <url>` writes the commit of the newest tag with a comment `# frozen: vX.Y.Z`.

In the templates of release `v2.3.1` or earlier, `rev:` is `v1.0.0`, a tag that does not exist. Change it to the current
release before your first commit, because pre-commit cannot get the hooks until then.

## See which version you use

```bash
# The version in your workflow files and in the pre-commit file
grep -rnE 'auto-code-scanning|scanning-repo-ref|scanning_repo_ref' .github/workflows
grep "rev:" .pre-commit-config.yaml

# The version of your copy of the platform ($PLATFORM is its folder)
cat "$PLATFORM/version.txt"

# All releases
git ls-remote --tags https://github.com/agenticcodingops/auto-code-scanning
```

## Go back to the previous version

For the workflow files, change every pin back to the old commit, as in
[Compare results after an upgrade](BUMP-THE-SCAN.md#rollback). Revert the whole commit of the upgrade only if it changed nothing
but pins. After a squash merge, a revert also removes the Terraform corrections from the same pull request.

For the local hooks:

1. Restore `hooks/`, `schemas/`, the shared files in `scripts/`, `.claude/hooks/` and `.scanning/configs/` from the old release, and with
   Lefthook also `lefthook.yml`. Keep your own lines in the settings. With pre-commit,
   also change `rev:` back. The push hooks run from the copied `hooks/` folder, so `rev:` alone leaves them on the newer release.
2. With pre-commit, empty its cache and install the commit hook again:

   ```bash
   pre-commit clean
   pre-commit install --hook-type pre-commit
   ```

   Install other hook types that you use in the same way, but not `pre-push`. Set-up installed a push hook of its own, and
   that one must stay.
3. Test it: run `lefthook run pre-commit --all-files` with Lefthook, or `pre-commit run --all-files` with pre-commit. Even with `--all-files`, the scanners of this
   platform read only what is staged. If nothing is staged, they pass without a scan. So then stage a real change and commit it, and do the
   [push test](TESTING-GUIDE-CONSUMING-REPO.md#4-test-a-push-that-stays-on-your-computer).

## What the version numbers mean

The numbers follow Semantic Versioning:

| Number | When it changes | Examples |
|-------------|-------------|---------|
| Major (X.0.0) | A change can break your set-up | A hook has a new name, an exit code has a new meaning, a hook is gone |
| Minor (0.X.0) | There is something new | A new hook, a new option, a new setting |
| Patch (0.0.X) | A correction | A bug, a setting, the documentation |

These changes are breaking:

- a hook gets a new name or is removed;
- an exit code gets a new meaning, for example if 1 no longer means findings;
- a script is removed, or needs other arguments;
- `.scanning/last-scan.json` or `scan-config.yaml` changes in a way that does not fit older files, for example a new name for
  `languages.*.build`, or a new required field in `fix_loop`;
- a field is removed from `schemas/unified-results.schema.json`.

These are not breaking:

- new hooks, which run only if you add them to the file of your runner;
- new optional arguments, and new fields in the schemas;
- a higher minimum version of a tool, or a newer version of the agent in the fix loop. The release notes name both;
- changes inside a hook that do not change how it behaves.

## Scanner versions
<a id="scanner-versions-in-the-terraform-scan"></a>

`reusable-scan.yml` installs exact versions, so every repository that pins the same release scans with the same tools and
rules. The rules of TFLint come from the settings at `scanning-repo-ref`. That is why it must be the same commit.

| Scanner | Version | Where it is pinned |
|---|---|---|
| Checkov | 3.4.5 | The SHA of `bridgecrewio/checkov-action` (v12.3141.0). Its `action.yml` names the image `ghcr.io/bridgecrewio/checkov:3.4.5` |
| Trivy | 0.76.2 | `TRIVY_VERSION` and `TRIVY_SHA256` in the step `Install Trivy`, which downloads the release and checks it. The four `aquasecurity/trivy-action` steps set `skip-setup-trivy` |
| TFLint | 0.66.0 | `tflint_version:` and `checksums:` of `terraform-linters/setup-tflint` |
| TFLint rules | terraform 0.17.0, azurerm 0.33.0, aws 0.50.0, google 0.41.0 | The `plugin` blocks in `configs/<cloud>/.tflint.hcl` |
| Snyk (optional) | 1.1308.4 | `npm install -g snyk@1.1308.4` in the step `Install Snyk CLI` of the job `scan-snyk` in [reusable-scan.yml](../.github/workflows/reusable-scan.yml) |

The log of each run shows the versions of Checkov, Trivy and TFLint, and the rules of TFLint. Two things can still change
without a new release. Trivy downloads its checks when it runs, and the step `Show Trivy version` prints their digest. For
Snyk, npm chooses the packages that Snyk itself needs at run time, and no step prints the version that it installed. Up to `v2.3.2`, the
Snyk job installed the latest version.

The local hooks use the version of each tool that is first on your `PATH`. ESLint and Prettier are different: by default the hooks use only the
programs in `SCAN_ESLINT_BIN` and `SCAN_PRETTIER_BIN`. `scan-config.yaml` holds no tool versions. After an upgrade, install the scanners of
the new release, so that your computer and GitHub use the same ones: see
[step 2 of the upgrade](UPGRADING.md#2-move-your-copy-of-the-platform-and-the-scanners).

The version of the agent in the fix loop also comes with the release that you pin. Changing
`fix_loop.claude_code_action_ref` in your `scan-config.yaml` does not change the agent that runs. [Pinned actions](SECURITY-MODEL.md#pinned-actions)
names the pinned version of `claude-code-action`, and says why CVE-2025-66032 does not affect it.

## Use a fork or a mirror
<a id="calling-a-fork-or-mirror"></a>

You do not need a copy of this repository. If your organisation requires one, the `uses:` line is not enough: it
chooses only the workflow file. The settings and helper scripts come from another input, which names the original
repository by default:

| Workflow | Input for your copy | What comes from it |
|---|---|---|
| `reusable-scan.yml` | `scanning-repository: <owner>/<repo>`, and `scanning-repo-ref` | The settings for each cloud and the helper scripts |
| `autonomous-fix.yml` | `scanning_repo: <owner>/<repo>`, and `scanning_repo_ref` | The script that checks the paths, `scripts/check-fix-allowlist.py` |
| `code-security-scan.yml` | None | Its helper is part of the workflow file |

If you change only `uses:`, the scan runs the workflow of your copy with the settings and scripts of the original.
Your copy must contain the commit that you pin, and the token of the calling workflow must be able to read it.

`pin-freshness.yml` has no such input. It always gets its script from `agenticcodingops/auto-code-scanning`, so it fails
if you pin a commit that exists only in your copy.

With pre-commit, use the address of your copy in `repo:` only for the hooks that run at commit. The push hook knows only the original address
and entries with `repo: local`. A push hook under the address of a copy gets no information from Git and blocks the push. So copy
`hooks/` from the commit that you pin, and list each push hook as a local entry with the same name:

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

Do this after set-up has checked your files, because that check expects the entries of the template. Then do the
[push test](TESTING-GUIDE-CONSUMING-REPO.md#4-test-a-push-that-stays-on-your-computer).

## If you use a very old release
<a id="upgrading-from-a-release-before-210"></a>

In `v2.0.9` and earlier, `reusable-scan.yml` did not scan everything that its name says. The entry for 2.1.0 in the
[changelog](../CHANGELOG.md) has the details:

- Checkov never ran. It refused its list of output formats and wrote no report, and the job stayed green.
- TFLint read only the root folder of the scan. It could not load its settings in the other folders, and those errors did not show.
- No Checkov finding could reach the comment on the pull request or the numbers.
- The workflow used Checkov 2.0.930 and the latest TFLint in each run. `v2.0.5` to `v2.0.9` installed Trivy 0.71.0.
  `v2.0.0` to `v2.0.4` named no version, so Trivy 0.65.0 was used, which cannot be installed there. In those releases, TFLint also had no
  settings.

So a green scan from `v2.0.5` to `v2.0.9` shows only that Trivy found nothing at the severities that block. A green scan
from `v2.0.0` to `v2.0.4` shows nothing.

After you move to a newer release:

- You see findings that the scan never showed: TFLint warnings and failed Checkov checks in the comment, and
  Checkov alerts in code scanning.
- A Checkov finding without a severity counts as HIGH, and so does a TFLint rule with the level `error`. HIGH findings block while
  `fail-on-findings` is true. The 2.1.0 entry in the changelog describes an older rule, where Checkov findings counted as MEDIUM.
- Checkov starts from `configs/<cloud>/.checkov.yaml` of the platform. See
  [which settings of your own it accepts](REUSABLE-WORKFLOWS.md#scanner-configuration).
- Set `scanning-repo-ref` to the same commit as `uses:`. From `v2.3.4`, each release uses its own tag if you leave it out.
  Earlier releases use `v1.0.0`, which is not a tag.

Record the old and new results with [Compare results after an upgrade](BUMP-THE-SCAN.md).

## Pin the other actions too

Every workflow of this repository pins the actions that it uses by commit SHA, with the version in a comment, because a tag can be
moved to other code. Do the same in your own workflow files. For example:
`actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`.

<a id="existing-bump-preconditions"></a><a id="release-managed-platform-references"></a>
If you maintain this repository, the steps to change a scanner or an action are in
[scanner maintenance](maintainers/SCANNER-MAINTENANCE.md), and the list of all pins is in the
[pin inventory](maintainers/PIN-INVENTORY.md).

## Next step

[Upgrade to a newer release](UPGRADING.md) moves all your pins and files together.
