# Example: application repository

These are the files that a repository with C# and TypeScript adds, with the starter tier and the Lefthook
runner. Compare them with your own files. This is not a project to run.

Set-up writes these files for you. To install the checks, follow
[Scan on your own computer](../../docs/QUICK-START-5MIN.md). If you want only the pull request check, you need one file:
see [Add one file](../../README.md#start-here-add-one-file).

## The files

| File | What it does | Where it comes from |
|---|---|---|
| `scan-config.yaml` | Your settings. `languages.csharp` and `languages.typescript` are on, so GitHub runs Semgrep for both. If you use the .NET hooks, set `languages.csharp.build.solution`, relative to `working_dir` | Set-up writes it, with `scripts/render-scan-config.py --tier starter --languages csharp,typescript` |
| `.github/workflows/code-security-scan.yml` | Runs Semgrep for each language and a Trivy secret scan, each with its own category in code scanning | A copy of `templates/workflows/code-security-scan.yml` |
| `.gitignore` | Leaves the reports out of Git, and keeps the scanner settings in `.scanning/configs/` | You add these lines: see [Complete set-up, step 6](../../docs/SETUP-GUIDE.md#6-track-the-policy-files) |
| `.gitattributes` | Keeps LF line endings in the copied files. The hooks need them, above all on Windows | You add these lines, in the same step |

Set-up also writes files that are not shown here, because they are large and must be exactly those of the
release: `lefthook.yml`, `hooks/`, `schemas/`, the shared
files in `scripts/`, the default settings (AWS) in `.scanning/configs/`, and the Claude Code hooks in `.claude/`. Commit them too.

## What you need on your computer

Lefthook runs Semgrep, `dotnet format`, ESLint and Prettier on the matching
staged files. Install these tools outside the repository, and set
`SCAN_ESLINT_BIN`, `SCAN_ESLINT_CONFIG`, `SCAN_PRETTIER_BIN` and
`SCAN_PRETTIER_CONFIG`. The set-up check skips the Terraform tools
while the repository has no Terraform files. [Tools to install first](../../docs/PREREQUISITES.md) has the list.

## What you change

- Replace the release tag on the `uses:` line with the full
  commit SHA that it points to, and keep the tag as a comment. See
  [Choose and pin a version](../../docs/VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to).
- Set the names of your branches under `on:`.
- For a private repository without code scanning, add `upload-sarif: false` under
  `with:`.

## Add the files in two pull requests

The scan reads `scan-config.yaml` from the branch that you merge into, not from the pull request. So the settings must be merged
first. Without them, the scan cannot find out the languages, and the secret scan cannot run.

<p align="center">
  <img src="../../docs/images/two-pull-requests.svg" width="520" alt="Two pull requests, settings first. Pull request 1 adds the settings: scan-config.yaml, .scanning/configs, hooks, schemas and scripts. Merge it into main. Pull request 2 adds the workflow files in .github/workflows. Its scan reads the settings from main.">
</p>

The second pull request shows these checks: `code-scan / Detect languages`,
`code-scan / Semgrep (csharp)`, `code-scan / Semgrep (typescript)` and
`code-scan / Secret scan`. After they have passed once, [make all of them required](../../docs/consumer-repo-setup-guide.md#branch-protection).

If one pull request turns a language on and also adds code in it, that code is not scanned until
the settings are merged.

## Next step

[Scan on your own computer](../../docs/QUICK-START-5MIN.md) installs these files.
