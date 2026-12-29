# Make slow checks faster

This page is for you if the checks on your computer take too long. You measure each hook, find the cause, change one thing and
measure again. The scan on GitHub does not change.

You need PowerShell 7, pre-commit, Python, Git and the scanners on your `PATH`, and [your copy of the platform](SETUP-GUIDE.md#3-get-the-release-and-the-scanners).

## How long the checks should take
<a id="performance-targets"></a>

These are our own targets. Nothing stops a hook that takes longer.

| What | Target | Why |
|--------|--------|-----------|
| One hook, at commit or push | Under 5 seconds | A commit stays quick |
| All commit hooks together | Under 10 seconds | You commit often |
| All push hooks together | Under 60 seconds | You push less often |
| A full scan of all files | Under 3 minutes | You do this only now and then |

`scripts/profile-hook-performance.ps1` checks the first three. The workflow `performance-check.yml` uses the same three limits in the platform's own repository, for scanner commands on test files. It does not run the hooks, and leaves some out,
such as `gitleaks`. Nothing measures the last target.

## 1. Measure your hooks

Set-up does not copy the measuring script into your repository. Run it from your copy of the platform, in the root of the repository that you want to measure. `$Platform` is the folder of that copy:

```powershell
# Profile the security hooks (3 iterations each)
& "$Platform/scripts/profile-hook-performance.ps1"

# More iterations for accuracy, with per-iteration output
& "$Platform/scripts/profile-hook-performance.ps1" -Iterations 5 -ShowVerbose
```

It measures `trivy-iac-critical`, `trivy-secrets`, `validate-suppressions` and `gitleaks` at commit, and `trivy-iac-full`, `checkov`, `checkov-strict` and `tflint` at push. You see the average time of each hook, `[OK]` or `[SLOW]` for the target of
5 seconds, and suggestions:

- `MIGRATE:` a commit hook needs more than 10 seconds on average, and should run at push.
- `OPTIMIZE:` a hook needs more than 5 seconds.
- `TOTAL TIME:` all commit hooks, or all push hooks, need too long together.

Know these limits before you trust the numbers:

- A commit hook runs with `pre-commit run <hook-id> --all-files --hook-stage pre-commit`. The secret hooks and `trivy-iac-critical` still read only what is staged, and the script never stages a file. For useful times, first stage typical files in a separate
  test repository.
- The script does not run Lefthook. If your repository has no `.pre-commit-config.yaml`, each commit hook is `[FAILED]`: time a real commit instead.
- A push hook runs as if you push `HEAD` to a new branch. It scans the Terraform files in `HEAD` that such a push selects, so you need at least one commit. If the push selects no Terraform
  file, the hook passes without a scan, and its short time proves nothing.
- A hook that does not succeed is `[FAILED]`. A finding counts as a failure too. Such a hook has no average, is not in the totals and gets no suggestion. The total is then `[INCOMPLETE]`, and cannot meet the target. Look at the failure first.
- The old option `-FixtureDir` is gone, and stops the script with an error.

The results are in `.scan-results/performance/performance-YYYY-MM-DD.json` and `performance-latest.json`. `iterations` lists the seconds of every run, `exit_codes` and `errors` belong to the same runs, and
`repository_directory` names the measured repository, in place of the old `fixture_directory`. A runner that is missing or does not start has no exit code, but a message. `status`, `succeeded`, `hooks_failed`, `pre_commit_complete` and
`pre_push_complete` tell you whether a hook failed or was only slow.

## 2. Find the cause

A slow hook usually has one of these causes:

- It downloads something: a database, a set of rules or a Terraform module.
- It has no cache, for example directly after you emptied it.
- It reads large files, such as generated code.
- It runs at commit, although it checks a lot. Such a hook belongs at push.

Time one command to see where the seconds go. With `TRIVY_DEBUG`, Trivy also shows its cache and its downloads:

```powershell
# Time one command
Measure-Command { trivy config . --severity CRITICAL }

# See Trivy's cache and download activity
$env:TRIVY_DEBUG = "true"
trivy config .
```

## 3. Change one thing

### Keep the caches

Trivy keeps its database and its rules in a folder. Give it a fixed place, so that each run finds it. In PowerShell, add this to your profile:

```powershell
# PowerShell (add to your profile)
$env:TRIVY_CACHE_DIR = "$HOME/.trivy-cache"
```

In Bash:

```bash
# Bash
export TRIVY_CACHE_DIR="$HOME/.trivy-cache"
```

TFLint keeps its plug-ins in the folder that you named in `SCAN_TFLINT_PLUGIN_DIR`. Leave that folder in place, and `tflint` does not download them again.

pre-commit keeps its hooks by itself. Empty that cache only if hooks behave strangely. The next run is then slow:

```bash
pre-commit clean
pre-commit install
```

### Run a slow hook at push

Quick checks belong at commit, and slow ones at push. The hooks start with these settings:

| Hook | Runs at | What it does |
|------|---------------|-------|
| `trivy-secrets` | Commit | Looks for secrets in staged files |
| `gitleaks` | Commit | Looks for secrets a second time |
| `trivy-iac-critical` | Commit | Quick Terraform scan, only CRITICAL |
| `validate-suppressions` | Commit | Checks the exceptions file |
| `trivy-iac-full` | Push | Terraform scan with every severity |
| `checkov`, `checkov-strict` | Push | Scan against policies |
| `tflint` | Push | Checks Terraform for mistakes |
| `snyk-iac` | Push | Optional |

The files for pre-commit also use hooks from other repositories at commit, such as `terraform_fmt` and `terraform_validate`.

With pre-commit, change `stages` in your `.pre-commit-config.yaml`:

```yaml
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: <release commit SHA>   # see VERSION-PINNING.md
    hooks:
      - id: trivy-iac-critical
        stages: [pre-commit]    # quick CRITICAL-only scan
      - id: trivy-iac-full
        stages: [pre-push]      # full severity scan at push time
      - id: checkov
        stages: [pre-push]
```

With Lefthook, the commit checks are under `pre-commit:` in `lefthook.yml`. The push checks are the list in `--hooks` of the command `scan-push-objects`, under `pre-push:`. You can add only these names to that list: `trivy-iac-full`, `checkov`, `checkov-strict`, `tflint`, `snyk-iac` and `dotnet-build`.

Do not move another check to push, also not `trivy-iac-critical`: it does not read the commits that you push. For all severities of Terraform at push, use `trivy-iac-full`.

The same is true for `gitleaks` and `trivy-secrets`. Both read what is staged, and after a commit nothing is staged. They would pass without reading the commits that you push.

### Scan fewer files

The commit hooks already read only staged files, and the push hooks only the files that the push changes. To run the hooks on one file with pre-commit, stage it first:

```bash
git add terraform/modules/s3/main.tf
pre-commit run --files terraform/modules/s3/main.tf
```

`--files` only decides which hooks start. `trivy-iac-critical`, `gitleaks` and `trivy-secrets` read what is staged, and pass without a scan if nothing for them is staged. `sqlfluff` is different: it takes the names of the staged SQL files, but reads them
from your disk.

You can also leave out generated code or examples in pre-commit:

```yaml
# .pre-commit-config.yaml
exclude: |
  (?x)^(
    examples/.*|
    tests/.*|
    \.terraform/.*
  )$
```

This list only decides if a hook starts. If you stage one of these files together with another Terraform file, `trivy-iac-critical` starts and can
scan both. See [Change the hooks in pre-commit](HOOK-REFERENCE.md#change-the-hooks-in-pre-commit).

The scan on GitHub still reads these files, unless you change its settings too. `gitleaks` does not use this list: it reads everything that is staged. So a secret in a file that you left out can still block the commit when any other
file is staged.

### Run several scanners at once

Lefthook already runs the commit checks at the same time. pre-commit runs them one after another. For a script of your own, PowerShell 7 can start several scanners together. This is an example to change, not a file that we ship:

```powershell
# Example only: your own script, for example parallel-scan.ps1
$jobs = @(
    { trivy config . --severity CRITICAL,HIGH },
    { tflint --config=.tflint.hcl }
)

$jobs | ForEach-Object -Parallel { & $_ } -ThrottleLimit 3
```

## 4. Measure again

Run the script again, and compare the result with the earlier file in `.scan-results/performance/`:

```powershell
& "$Platform/scripts/profile-hook-performance.ps1"
```

You are done when every commit hook needs less than 5 seconds, all commit hooks less than 10 and all push hooks less than 60.

If a slow check stops urgent work before you have fixed it, see [If you must skip a check](DEVELOPER-WORKFLOW.md#if-you-must-skip-a-check). The pull request is still scanned.

## Next step

[Work with the checks every day](DEVELOPER-WORKFLOW.md).
