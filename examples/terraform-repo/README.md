# Example: Terraform repository

These are the files that a Terraform repository adds, with the starter tier and the Lefthook
runner. Compare them with your own files. This is not a project to run.

Set-up writes these files for you. To install the checks, follow
[Scan on your own computer](../../docs/QUICK-START-5MIN.md). If you want only the pull request check, you need one file:
see [Add one file](../../README.md#start-here-add-one-file).

## The files

| File | What it does | Where it comes from |
|---|---|---|
| `scan-config.yaml` | Your settings: which languages GitHub scans, the path of the exceptions file, and the optional fix loop. Only `languages.terraform` is on | Set-up writes it, with `scripts/render-scan-config.py --tier starter --languages terraform` |
| `.github/workflows/terraform-scan.yml` | Runs the Terraform scan: Trivy, Checkov and TFLint. It fails on CRITICAL and HIGH findings, uploads the results and writes the comment | A copy of `templates/workflows/terraform-scan.yml` |
| `.github/workflows/code-security-scan.yml` | Runs the application code scan. Here it runs only its secret scan over the whole repository, because no application language is on | A copy of `templates/workflows/code-security-scan.yml` |
| `.gitignore` | Leaves the reports out of Git, and keeps the scanner settings in `.scanning/configs/` | You add these lines: see [Complete set-up, step 6](../../docs/SETUP-GUIDE.md#6-track-the-policy-files) |
| `.gitattributes` | Keeps LF line endings in the copied files. The hooks need them, above all on Windows | You add these lines, in the same step |

Set-up also writes files that are not shown here, because they are large and must be exactly those of the
release: `lefthook.yml`, `hooks/`, `schemas/`, the shared
files in `scripts/`, the settings for your cloud in `.scanning/configs/`, and the Claude Code hooks in `.claude/`. Commit them too.

## What you change

- Replace the release tag on each `uses:` line and in `scanning-repo-ref` with the full
  commit SHA that it points to, and keep the tag as a comment. See
  [Choose and pin a version](../../docs/VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to).
- Set `cloud-provider` to `aws`, `azure` or `gcp`. If your Terraform is not in the root, set
  `terraform-directory` too.
- Set the names of your branches under `on:`.
- For a private repository without code scanning, add `upload-sarif: false` under
  `with:` in both workflow files.

## Add the files in two pull requests

The scan reads its settings from the branch that you merge into, not from the pull request. So the settings must be merged
first. Without them, the scan cannot find out the languages, and the secret scan cannot run.

<p align="center">
  <img src="../../docs/images/two-pull-requests.svg" width="520" alt="Two pull requests, settings first. Pull request 1 adds the settings: scan-config.yaml, .scanning/configs, hooks, schemas and scripts. Merge it into main. Pull request 2 adds the workflow files in .github/workflows. Its scan reads the settings from main.">
</p>

After the checks of the second pull request have passed once, [make them required](../../docs/consumer-repo-setup-guide.md#branch-protection).

## Next step

[Scan on your own computer](../../docs/QUICK-START-5MIN.md) installs these files.
