# Settings for each cloud

You can scan Terraform for AWS, Azure and Google Cloud. The cloud that you choose decides the rules of TFLint and
the settings of Checkov. This page shows how to change the cloud, and what to do when one repository uses more than one.

You need a repository where the checks are set up. For the first installation, give your cloud to set-up:
[Scan on your own computer](QUICK-START-5MIN.md) shows the command. If you use only the pull request check, set
`cloud-provider` in the workflow file to `aws`, `azure` or `gcp`, and nothing else on this page is needed for one cloud.

## What depends on the cloud

| File | What it holds |
|------|-----|
| `configs/<cloud>/.checkov.yaml` | The settings of Checkov, with a list of checks to skip. The list is empty, so all checks run |
| `configs/<cloud>/.tflint.hcl` | The TFLint plug-in and its rules: `tflint-ruleset-aws`, `tflint-ruleset-azurerm` or `tflint-ruleset-google` |
| `configs/<cloud>/policy-overlay.yaml` | Examples of rules that an organisation can have, such as required tags and names. No scanner reads it, so it enforces nothing |
| `configs/common/noisy-checks-<cloud>.yaml` | Checks that often report a false positive, and that you can turn off while you start |

`<cloud>` is `aws`, `azure` or `gcp`. Trivy, Gitleaks and the check of the exceptions file work the same for every cloud.

To enforce a rule of your organisation, use a rule of a scanner. For tags on AWS, for example, use
`aws_resource_missing_tags` in `configs/aws/.tflint.hcl`.

## Change the cloud of a repository

`$PLATFORM` is your copy of the platform, from [Complete set-up](SETUP-GUIDE.md#3-get-the-release-and-the-scanners).

1. Commit your work. Set-up replaces files without asking.
2. From the root of your repository, run set-up with the new cloud:

   ```bash
   # Use your own --languages, --tier and --hooks-runner values
   python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider azure --tier standard

   # Review everything that setup rewrote
   git diff
   ```

   Do not add `--force`: it replaces your `scan-config.yaml`. The cloud settings are replaced without it.
3. Put back your own edits. Set-up also replaces `lefthook.yml` and the workflow files, with their pinned commits.
4. Set `cloud-provider: azure` in `.github/workflows/terraform-scan.yml`. Set-up leaves it at `aws`.
5. Set `SCAN_TFLINT_CONFIG` to a copy of `configs/azure/.tflint.hcl` outside your repository, as in
   [Complete set-up](SETUP-GUIDE.md#tflint-for-terraform).
6. Stage and commit the changes that you reviewed:

   ```bash
   # Stage and commit the reviewed changes
   git add .scanning/configs/ .github/workflows/terraform-scan.yml
   git commit -m "chore: switch security scanning to Azure cloud provider"
   ```

Set-up copies three files into `.scanning/configs/`. `.checkov.yaml` has an empty `skip-check` list for your own exceptions.
`.tflint.hcl` is there for reference: the hook reads your copy outside the repository. No scanner reads
`policy-overlay.yaml`.

The templates for the three clouds (`templates/aws/`, `templates/azure/`, `templates/gcp/`) have the same hooks. They differ
only in their comments and in the settings files that set-up copies.

## Scan more than one cloud in a repository

Keep each cloud in a folder of its own, for example `aws/` and `azure/`. On GitHub, each folder can then have its own
scan and settings. On your computer, the hooks use the settings of one cloud.

### 1. Set up the main cloud

Follow [Scan on your own computer](QUICK-START-5MIN.md) with the cloud that you use most. The local hooks do not choose other
settings for each folder.

### 2. Know the limit of the local checks

Each hook decides itself which files it scans. The `files:` line of a runner decides only whether the hook starts. It does not change
the files or the settings. So more settings files in your repository do not change what the local hooks use.

Do not give the hooks a TFLint file from inside the repository or other Checkov options to make a profile for each cloud. If you write a
runner of your own for more than one cloud, test it separately, and give each cloud its own TFLint file and plug-in
folder outside the repository. The set-up check accepts only the shipped file for one cloud.

### 3. Add one workflow file for each cloud

Do not use one call with a `strategy.matrix`. All calls from one workflow file on the same branch are in the same concurrency
group, so one can cancel the other. See [concurrency](REUSABLE-WORKFLOWS.md#concurrency). Two uploads
with the same tool and category in one workflow run also make that run fail
([GitHub Docs](https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/uploading-a-sarif-file-to-github)).

```yaml
# .github/workflows/terraform-scan-aws.yml
name: Terraform Security Scan (AWS)
on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch:
permissions:
  contents: read
jobs:
  scan:
    permissions:
      contents: read
      actions: read
      security-events: write
      pull-requests: write
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.2.0 # x-release-please-version
    with:
      terraform-directory: aws
      cloud-provider: aws
      scanning-repo-ref: v3.2.0 # x-release-please-version
```

Replace both release tags with the full commit SHA of that release, as in
[Choose and pin a version](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to). If you must
call a fork or a mirror that you reviewed, see
[Use a fork or a mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).

Copy the file to `.github/workflows/terraform-scan-azure.yml`, with
`name: Terraform Security Scan (Azure)`, `terraform-directory: azure` and
`cloud-provider: azure`. Each file needs its own `name:`.

### 4. Choose the cloud that code scanning shows

Both calls upload to the same categories: `trivy-iac`, `trivy-secrets`,
`checkov` and `snyk-iac`. For one commit, a later upload with the same tool and category replaces the
earlier one ([GitHub Docs](https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/uploading-a-sarif-file-to-github)), so
code scanning keeps the results of only one cloud.

Keep `upload-sarif: true` for the cloud whose alerts you want in code
scanning, and set `upload-sarif: false` for the others. This does not change the pass or fail result or the comment of each scan.

To upgrade these files, follow [Compare results after an upgrade](BUMP-THE-SCAN.md), with each file name in
place of `terraform-scan.yml`. Do steps 3 and 6 once for each file, keep the results of each cloud apart, and move the pins of
all the files in the one pull request of step 4.

## Terraform in several folders

You do not need a setting for this. The local hooks find the folders that hold changed Terraform files and scan
only those.

## Next step

[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md).
