# Upgrade to a newer release

Use this guide to move a repository that already uses the platform to a newer release. The
workflow files, the copied hooks and the hook settings must all come from **one** release, so you
move them together, in one pull request.

| Your repository has | Follow |
|---|---|
| Only the workflow files in `.github/workflows/` | [Workflow files only](#workflow-files-only) |
| Also `lefthook.yml` or `.pre-commit-config.yaml` from this platform | [Workflow files and local hooks](#workflow-files-and-local-hooks) |

Going to a stricter set of hooks is a different task: see the
[tier upgrade guide](TIER-UPGRADE-GUIDE.md).

## Before you start

1. **Read what changed.** In the [changelog](../CHANGELOG.md), read every entry from your version
   to the new one. If you come from version 2 or an early version 3, also read the
   [version-specific migration notes](CONSUMER-MIGRATION.md#version-specific-migration-notes).
2. **Expect new findings.** A newer scanner can report a problem that the old one missed. Do the
   upgrade in a pull request of its own, so you can see which findings are new.

To see which version you have, look for the pins:

```bash
grep -rnE 'auto-code-scanning|scanning-repo-ref|scanning_repo_ref' .github/workflows
grep -n -A1 'agenticcodingops/auto-code-scanning' .pre-commit-config.yaml 2>/dev/null
```

The commands below use Bash, and the [GitHub CLI](https://cli.github.com/) (`gh`) where shown.

## Workflow files only

1. Print the newest release and the commit it points to:

   ```bash
   TAG="$(gh release view -R agenticcodingops/auto-code-scanning --json tagName -q .tagName)"
   SHA="$(gh api "repos/agenticcodingops/auto-code-scanning/commits/$TAG" -q .sha)"
   echo "$SHA # $TAG"
   ```

2. On a new branch, change the pins. In every workflow file that calls the platform, replace the
   part after `@` with that line. Where the file has `scanning-repo-ref`, or
   `scanning_repo_ref` in the fix loop's `autonomous-fix.yml`, give it the same SHA:

   ```yaml
       uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # <tag>
       with:
         scanning-repo-ref: <commit-sha>
   ```

   **Dependabot changes only the `uses:` line.** If it opened the pull request, change
   `scanning-repo-ref` and `scanning_repo_ref` there yourself.

3. Open a pull request and wait for the scan. **Expected result:** every scan job is green.
   Handle each new finding before you merge: fix it, or approve an exception as in
   [handle a false positive](FALSE-POSITIVES.md).

**To undo it,** revert the pull request.

Do you need a record of every finding that appeared or disappeared, for example for an audit?
Then follow the longer runbook, [bump the scan](BUMP-THE-SCAN.md).

## Workflow files and local hooks

You need the platform clone from [Getting started, step 4](SETUP-GUIDE.md#4-obtain-and-pin-the-release)
and the same terminal settings as for a commit: the scanner environment is active, and the
`SCAN_*` variables are set.

### 1. Start from a clean branch

Setup replaces files without asking. Git is your backup, so commit everything first. This command
must print nothing:

```bash
git status --short
```

Then create the branch:

```bash
git switch -c chore/upgrade-scanning
```

### 2. Move the platform clone and the scanners

```bash
PLATFORM="$HOME/tools/auto-code-scanning"   # your platform clone
git -C "$PLATFORM" fetch --tags origin
TAG="vX.Y.Z"                                # the release you want
git -C "$PLATFORM" checkout --detach "$TAG^{commit}"
SHA="$(git -C "$PLATFORM" rev-parse HEAD)"; echo "$SHA"
python "$PLATFORM/scripts/install-scanner.py" trivy
python "$PLATFORM/scripts/install-scanner.py" tflint
python "$PLATFORM/scripts/install-scanner.py" gitleaks
```

Python packages do not move by themselves. Compare the versions in
[Getting started, step 1](SETUP-GUIDE.md#1-prerequisites) with yours, and install the ones that
changed. For Terraform, also compare your external TFLint file with the new
`configs/<cloud>/.tflint.hcl` in the platform clone, and copy the changes.

### 3. Prepare the pre-commit file

Skip this step if you use Lefthook.

Setup keeps an existing `.pre-commit-config.yaml`, but its check at the end accepts only the new
release's own template. So use the template for now, and put your changes back in step 5:

```bash
TIER=standard   # your tier: starter, standard or strict
cp "$PLATFORM/templates/$TIER/pre-commit-config.yaml" .pre-commit-config.yaml
```

### 4. Run setup again

Use the same options as the first time. For example, for Terraform on AWS:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard
```

Name every language you use: the options also decide which files setup writes. With pre-commit, add
`--hooks-runner pre-commit`, because Lefthook is the default. Do not add `--force`: it replaces your
`scan-config.yaml`.

**Expected result:** the last lines contain `=== SETUP COMPLETE ===`. If you see
`SETUP COMPLETED WITH ERRORS`, read [troubleshooting](TROUBLESHOOTING.md#setup-verification-output).

### 5. Put your own settings back

| Setup keeps | Setup replaces |
|---|---|
| `scan-config.yaml`, `.pre-commit-config.yaml`, `.claude/settings.json`, `.scan-suppressions.yaml`, `.scan-baseline/`, your own files in `.scanning/configs/` such as `.trivyignore` | `hooks/`, `schemas/`, the platform's files in `scripts/`, `.claude/hooks/`, `lefthook.yml`, `.checkov.yaml`, `.tflint.hcl` and `policy-overlay.yaml` in `.scanning/configs/`, and the platform's files in `.github/workflows/` |

See what setup did to the files that you may have changed:

```bash
git diff -- lefthook.yml .pre-commit-config.yaml .scanning/configs .github/workflows
```

Put back your own lines, such as `skip-check` entries, extra hooks or `upload-sarif: false`. For
Azure or Google Cloud, also set `cloud-provider` in `terraform-scan.yml` again: setup writes `aws`.
Do not put back old lines of `hooks/`, `schemas/` or `scripts/`: those files must match the release.

A diff of `lefthook.yml` or `.pre-commit-config.yaml` with your lines in it is expected. Setup's
check would now reject the file, so do not run setup again after this step.

### 6. Pin the new commit

Setup wrote the release tag into the workflow files. Replace it with the commit:

```bash
sed -i.bak -E \
  -e "s|(auto-code-scanning/.github/workflows/[a-z-]+\.yml@)$TAG.*|\1$SHA # $TAG|" \
  -e "s|^( *scanning[-_]repo[-_]ref: *)\"?$TAG.*|\1$SHA # $TAG|" .github/workflows/*.yml
rm .github/workflows/*.bak
grep -rnE 'auto-code-scanning|scanning-repo-ref|scanning_repo_ref' .github/workflows
```

With pre-commit, also set `rev:` of the `agenticcodingops/auto-code-scanning` entry to the commit.
Every line must now show the same SHA.

### 7. Test and merge

```bash
git add -A
git commit -m "chore: upgrade security scanning to $TAG"
git push -u origin chore/upgrade-scanning
```

**Expected result:** the hooks run at the commit and at the push, and both pass. Also change one
file of each language you use, and look for its hook in the output. Then open the pull request and
handle new findings as in [workflow files only](#workflow-files-only).

The scan of a pull request reads `scan-config.yaml` and the scanner files from the base branch. So
it uses your new settings only after the merge.

**After the merge,** everyone who uses the hooks repeats step 2 on their own computer.

### Undo it

Revert the pull request. Then move the platform clone and the scanners back: repeat step 2 with
the old tag. With pre-commit, also run `python hooks/pre-push.py --install-pre-commit`.

## Next step

- Prove that the hooks still block: [consumer acceptance tests](TESTING-GUIDE-CONSUMING-REPO.md).
- A finding is wrong: [handle a false positive](FALSE-POSITIVES.md).
- Why commits and not tags: [version pinning](VERSION-PINNING.md).
