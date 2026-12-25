# Developer Workflow Guide

Day-to-day guide for working with security scanning hooks in your Terraform repository.

## What Happens When You Commit

Install through [Getting started](SETUP-GUIDE.md). The runner manifest chooses
which hooks run. Security hooks read captured staged bytes; Terraform siblings
provide context, but findings are selected for changed files. Formatters and
SQLFluff read the working tree. Common security hooks include:

| Hook | What it checks | Blocks on |
| ---- | -------------- | --------- |
| **trivy-iac-critical** | Terraform misconfigurations | CRITICAL severity |
| **trivy-secrets** | Hardcoded secrets, API keys | Any secret found |
| **gitleaks** | Leaked credentials (patterns) | Any match found |

If all hooks pass, your commit goes through. If a finding is detected, the commit is blocked and you'll see details like:

```
[trivy-iac-critical] Scanning... (9 files in 1 directories)
[trivy-iac-critical]
[trivy-iac-critical]   CRITICAL  aws-vpc-no-public-egress-sgr  main.tf:68-68
[trivy-iac-critical]     A security group rule should not allow unrestricted egress to any IP address.
[trivy-iac-critical]     Resource: aws_security_group.example
[trivy-iac-critical]     Fix: Set a more restrictive cidr range
[trivy-iac-critical]
[trivy-iac-critical] FAIL: 1 findings (1 critical, 0 high, 0 medium, 0 low)
```

## What Happens When You Push (Standard/Strict tiers)

Pre-push hooks consume Git's complete ref transaction and read the exact pushed
objects, independently of the index and worktree. New branch selection is scoped
to the destination remote. Lefthook uses Checkov, TFLint and .NET build; the
standard/strict pre-commit manifests differ. These available hooks are not all
installed by every tier:

| Hook | What it checks | Blocks on |
| ---- | -------------- | --------- |
| **trivy-iac-full** | All misconfiguration severities (hardcoded, not config-driven) | CRITICAL, HIGH, MEDIUM, LOW |
| **checkov** | Policy-as-code checks | Per config |
| **checkov-strict** | Hard-fail CRITICAL+HIGH | CRITICAL, HIGH ([known limit](HOOK-REFERENCE.md#checkov-strict): built-in checks have no severity and pass) |
| **tflint** | Terraform linting rules | Any issue |

The strict pre-commit template also runs **validate-suppressions**, at commit. It blocks on invalid
entries in the suppression file.

## Reading the Output

The Trivy IaC hooks print each finding like this. Other hooks print other fields. The Bash
versions of the Trivy, Checkov and TFLint hooks need `jq` to print them:

```
[hook-name]   SEVERITY  RULE_ID  file.tf:start-end
[hook-name]     Description of the issue
[hook-name]     Resource: the_terraform_resource
[hook-name]     Fix: How to resolve it
```

- **SEVERITY**: CRITICAL, HIGH, MEDIUM, or LOW
- **RULE_ID**: The scanner rule (e.g., `AVD-AWS-0057`, `CKV_AWS_18`)
- **file:line**: Exact location in your code
- **Fix**: Remediation guidance

## Option 1: Fix the Finding

This is the preferred approach. Use the output to fix the issue directly:

```hcl
# BEFORE (CRITICAL: unrestricted egress)
resource "aws_security_group_rule" "egress" {
  type        = "egress"
  cidr_blocks = ["0.0.0.0/0"]    # <-- flagged
}

# AFTER (restricted to VPC CIDR)
resource "aws_security_group_rule" "egress" {
  type        = "egress"
  cidr_blocks = [var.vpc_cidr]    # <-- fixed
}
```

Then re-stage and commit:

```bash
git add main.tf
git commit -m "fix: restrict security group egress to VPC CIDR"
```

## Option 2: Suppress the Finding

First check `suppressions.file` in `scan-config.yaml`. The examples below use its
default, `.scan-suppressions.yaml`; if customized, create, validate and commit that
configured path instead. A registry at an unused default path has no scan effect.

The registry applies to the Terraform CI gate and to `scripts/scan.py`. The local Git hooks
do not read it when they scan, so an entry does not unblock a commit or push. For a reviewed
false positive in a local hook, use that scanner's own file in `.scanning/configs/`:
`.trivyignore` for Trivy IaC, `.gitleaks.toml` for Gitleaks, or `skip-check` in
`.checkov.yaml` for Checkov. These can hide more than one occurrence, so keep them narrow.

For a reviewed false positive or accepted risk, create a schema-2.0 occurrence
entry in `.scan-suppressions.yaml`, using the fingerprint emitted by the current
scan. It binds the tool, rule, path, resource, lines and source-content hash.
Broad file globs do not approve new occurrences. HIGH/CRITICAL entries need
security approval, and expiry is capped at 180 days. Follow
[suppression governance](SUPPRESSION-GOVERNANCE.md) for the complete format.

Validate and commit the reviewed registry:

```bash
python scripts/validate-suppressions.py .scan-suppressions.yaml --ci
git add .scan-suppressions.yaml
git commit -m "chore: record reviewed occurrence exceptions"
```

## Option 3: Skip Specific Hooks (Temporary)

For the alternative pre-commit runner, `SKIP` bypasses named hooks for one command.
Use only under your team's reviewed exception process; CI still enforces scanning.
These commands use Bash syntax. With Lefthook, `LEFTHOOK=0 git commit ...` skips all
its hooks for one command (see the header of `lefthook.yml`).

```bash
# Skip one hook
SKIP=trivy-iac-critical git commit -m "wip: work in progress"

# Skip multiple hooks
SKIP=trivy-iac-critical,terraform_validate git commit -m "wip: terraform changes"

# Skip only our security hooks (keep formatting hooks)
SKIP=trivy-iac-critical,trivy-secrets,gitleaks git commit -m "wip: will fix findings later"
```

**Important:** `SKIP` only applies to the current command. The next commit will run all hooks normally.

## Option 4: Emergency Bypass (All Hooks)

For urgent production fixes, skip ALL hooks:

```bash
git commit --no-verify -m "hotfix: production issue"
```

**Use sparingly.** CI still scans the pull request, but nothing in your repository reports that
the hooks were skipped: setup does not install a bypass detector.

## Handling Pre-Existing Findings

Terraform security scans include indexed sibling context and select changed files.
Hosted whole-tree scans can still reveal existing debt. Fix findings or record
reviewed exact occurrences in a schema-2.0 baseline; new or changed occurrences
remain visible. Pull-request policy comes from the exact base commit, so an
exception added in a pull request becomes effective after it merges into that base.
See [baselines](SETUP-GUIDE.md#9-suppressions-and-baselines).

## Quick Reference

| I want to... | Command |
| ------------ | ------- |
| See what hooks are installed | Inspect `lefthook.yml` or `.pre-commit-config.yaml` |
| Run hooks manually | `lefthook run pre-commit --all-files` or `pre-commit run --all-files` |
| Run a specific hook | `pre-commit run trivy-iac-critical --all-files` |
| Run with verbose output | `SCAN_VERBOSE=1 pre-commit run --all-files` |
| Skip a specific hook | `SKIP=hook-id git commit -m "message"` |
| Skip all hooks | `git commit --no-verify -m "message"` |
| View last scan results | `cat .scanning/last-scan.json` |
| Validate suppressions | `python scripts/validate-suppressions.py .scan-suppressions.yaml --ci` |
| Clear pre-commit cache | `pre-commit clean` |
| Upgrade installed hooks | Follow [the coordinated upgrade](SETUP-GUIDE.md#10-upgrade-between-releases) |

## Common Hook IDs for SKIP

| Hook ID | Scanner | Stage |
| ------- | ------- | ----- |
| `trivy-iac-critical` | Trivy IaC (CRITICAL only) | pre-commit |
| `trivy-secrets` | Trivy secrets | pre-commit |
| `gitleaks` | Gitleaks secrets | pre-commit |
| `trivy-iac-full` | Trivy IaC (all severities) | pre-push |
| `checkov` | Checkov policies | pre-push |
| `checkov-strict` | Checkov CRITICAL+HIGH | pre-push |
| `tflint` | TFLint linting | pre-push |
| `snyk-iac` | Snyk IaC (optional) | pre-push |
| `validate-suppressions` | Suppression file | pre-commit |
| `trailing-whitespace` | Whitespace fixer | pre-commit |
| `terraform_fmt` | Terraform format | pre-commit |
| `terraform_validate` | Terraform validate | pre-commit |

## Understanding the Scan Scope

| File type staged | What gets scanned |
| ---------------- | ----------------- |
| Only non-Terraform files (.yaml, .md, etc.) | Secret hooks scan staged files only. IaC hooks skip entirely. |
| Terraform files (.tf) | IaC hooks include indexed module context and report selected changed files. Secret hooks scan staged files only. |
| Mix of both | Both IaC and secret hooks run on their respective scopes. |

**Why does trivy-iac scan the whole module directory?**

IaC security rules need full context. A `main.tf` resource might reference a variable in `variables.tf` or use a local from `locals.tf`. Scanning a single file in isolation would miss cross-file dependencies and produce false results.

## Enabling Snyk IaC (Optional)

Snyk IaC provides additional commercial security scanning on top of the open-source tools. Enable it only with a license and provisioned CLI. A selected missing CLI blocks by default; missing authentication warns and skips. CI enforces enabled scanner health independently.

### Prerequisites

1. A Snyk organisation licence and API token
2. Node.js/npm installed

### Setup

```bash
# Install the Snyk CLI
npm install -g snyk

# Authenticate (opens browser for login, or use SNYK_TOKEN)
snyk auth

# Verify it's working
snyk whoami
```

### Enable the hook

Edit `.pre-commit-config.yaml` and uncomment the `snyk-iac` block:

```yaml
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: v3.1.6  # x-release-please-version
    hooks:
      # ... existing hooks ...
      # Uncomment below to enable Snyk IaC scanning
      - id: snyk-iac
        stages: [pre-push]
```

### How it works

| Behaviour | Detail |
| --------- | ------ |
| Stage | **pre-push** (runs on `git push`, not `git commit`) |
| Scope | Scans the Terraform directories changed by the commits being pushed |
| Tool missing | **Blocks the push**: `snyk not found; scan incomplete`. Install the Snyk CLI, or leave the hook commented out. `SCAN_ALLOW_TOOL_ERRORS=1` turns this into a warning for a local experiment only |
| Auth check | If `SNYK_TOKEN` is not set, runs `snyk whoami`. If that fails, the hook warns and **allows the push** without scanning |
| Policy file | Automatically uses `.snyk` in your repo root if present |

### Snyk-specific suppression

You can create a `.snyk` policy file in your repo root to ignore specific issues:

```yaml
# .snyk
version: v1.5.0
ignore:
  SNYK-CC-TF-63:
    - "*":
        reason: "Accepted risk: egress required for NAT gateway"
        expires: "2026-06-01T00:00:00.000Z"
```

### Enable Snyk in CI

Add `enable-snyk: true` to your workflow and ensure `SNYK_TOKEN` is in your repository secrets:

```yaml
jobs:
  security:
    permissions:
      contents: read
      actions: read
      security-events: write
      pull-requests: write
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@v3.1.6 # x-release-please-version
    with:
      terraform-directory: "."
      cloud-provider: "aws"
      scanning-repo-ref: "v3.1.6" # x-release-please-version
      enable-snyk: true
    secrets:
      SNYK_TOKEN: ${{ secrets.SNYK_TOKEN }}
```

In your repository, replace both `v3.1.6` values with the release's full commit SHA <!-- x-release-please-version -->
([how](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to)).
`reusable-scan.yml` reads configuration from `agenticcodingops/auto-code-scanning`
by default; for a fork or mirror, see
[Calling a fork or mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).
Require setup and scanner jobs as well as aggregation; incomplete scans block.

The `scan-snyk` job installs an exact `snyk` CLI version from npm (its `Install Snyk
CLI` step). Up to and including v2.3.2 it installed the latest on each run.
See [REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md) for every input.

## Switching Cloud Providers

The scanning hooks work with **AWS**, **Azure**, and **GCP** Terraform code. The cloud provider setting controls which tool configurations (Checkov policies, tflint rulesets) are copied. Run the commands below from your repository's root. `$PLATFORM` is your [platform clone](SETUP-GUIDE.md#4-obtain-and-pin-the-release).

### Setting up for Azure

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider azure --tier standard
```

This copies Azure-specific configs to `.scanning/configs/`:

- `.checkov.yaml` -- Checkov settings, with an empty `skip-check` list for your own exclusions
- `.tflint.hcl` -- Azure tflint ruleset (`tflint-ruleset-azurerm`); the hook reads your external copy, not this file
- `policy-overlay.yaml` -- example Azure organisational policies; no scanner reads this file

### Setting up for GCP

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider gcp --tier standard
```

### Setting up for AWS

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard
```

### Switching an existing repo

If your repo already has scanning installed and you need to switch cloud provider:

```bash
# Use your own --languages, --tier and --hooks-runner values
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider azure --tier standard

# Review everything that setup rewrote
git diff
```

Do not add `--force`: it replaces your `scan-config.yaml`, and the provider configs are
overwritten without it. Then:

1. Restore your own edits. Setup also overwrites `lefthook.yml` and the caller workflows,
   including their SHA pins.
2. Set `cloud-provider: azure` in `.github/workflows/terraform-scan.yml`. Setup leaves it at `aws`.
3. Point `SCAN_TFLINT_CONFIG` at an external copy of `configs/azure/.tflint.hcl`. See
   [Getting started](SETUP-GUIDE.md#5-install-local-hooks).

```bash
# Stage and commit the reviewed changes
git add .scanning/configs/ .github/workflows/terraform-scan.yml
git commit -m "chore: switch security scanning to Azure cloud provider"
```

### Multi-cloud repos

If your repository contains Terraform for multiple cloud providers, see [MULTI-CLOUD.md](MULTI-CLOUD.md) for configuration guidance.

### Cloud-specific template differences

The cloud-specific templates (`templates/aws/`, `templates/azure/`, `templates/gcp/`) are identical in hook configuration -- they differ only in the comments and the configs copied to `.scanning/configs/`. All hooks work the same regardless of cloud provider; the provider setting mainly changes the tflint ruleset. The Checkov settings start out the same for all three.

## Choosing a Tier

| Tier | Hooks (pre-commit runner) | Best for | Setup command |
| ---- | ----- | -------- | ------------- |
| **starter** | trivy-secrets, detect-private-key, terraform_fmt, file hygiene | New adopters, minimal friction | `--tier starter` |
| **standard** | All starter + gitleaks, trivy-iac-critical, terraform_validate, tflint, check-json, snyk-iac (optional) | Most teams | `--tier standard` |
| **strict** | All standard + trivy-iac-full, checkov-strict, validate-suppressions, terraform_docs, snyk-iac (optional) | Security-sensitive projects | `--tier strict` |

These hook lists come from `templates/<tier>/pre-commit-config.yaml` and apply only with
`--hooks-runner pre-commit`. Lefthook, the default runner, installs the same hooks for
every tier, application-code hooks included; with it, `--tier` picks only the
`scan-config.yaml` template.

Do not upgrade tiers by just re-running setup with `--force`: `--hooks-runner` defaults
to `lefthook`, so omitting it silently switches an existing pre-commit consumer's runner.
Even passing `--hooks-runner pre-commit` explicitly does not add the new tier's hooks to
an existing `.pre-commit-config.yaml` — setup only writes that file when it is absent.
See [TIER-UPGRADE-GUIDE.md](TIER-UPGRADE-GUIDE.md) for the runner-preserving migration
that actually adds them.

## Getting Help

- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) -- Common issues and fixes
- [HOOK-REFERENCE.md](HOOK-REFERENCE.md) -- Detailed hook documentation
- [SUPPRESSION-GOVERNANCE.md](SUPPRESSION-GOVERNANCE.md) -- Full suppression process
- [SEVERITY-MAPPING.md](SEVERITY-MAPPING.md) -- How severities map across tools
- [Getting started](SETUP-GUIDE.md) -- Canonical installation path
- [MULTI-CLOUD.md](MULTI-CLOUD.md) -- Multi-cloud repository configuration
- [Getting started](SETUP-GUIDE.md) -- Initial setup
