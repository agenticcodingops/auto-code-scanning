# Move to a stricter tier

A tier is a starting set of settings: `starter`, `standard` or `strict`. This page shows what each tier blocks, and how to move a
repository to the next one.

You need a repository where the checks are set up: see [Scan on your own computer](QUICK-START-5MIN.md).

The tier matters mostly for pre-commit. It decides two things:

- which `scan-config.yaml` set-up writes (`templates/scan-config/<tier>.yaml`);
- with pre-commit only, which `.pre-commit-config.yaml` set-up writes (`templates/<tier>/pre-commit-config.yaml`).

Lefthook, the default runner, has one file for every tier, `templates/lefthook/lefthook.yml`. If you use Lefthook, you already
have all its hooks, and another tier changes none of them.

| Tier | Good for |
|---|---|
| starter | Teams that begin: secrets, private keys, the Terraform format and simple file checks |
| standard | Most teams: it adds Gitleaks, a check for CRITICAL Terraform findings, `terraform_validate`, TFLint and a JSON check |
| strict | Projects with high security needs: it adds all severities at push, strict Checkov, a check of the exceptions file and Terraform documentation |

## What each tier blocks

A hook starts when you stage or push a matching file. If it finds something at or above its own limit, it blocks. It also blocks when its
tool or a required settings file is missing. [Local checks, one by one](HOOK-REFERENCE.md) describes each hook.

The column "Lefthook" is the same for all tiers. The other three columns are for pre-commit.

At commit:

| Hook | Runs for | Lefthook | starter | standard | strict |
|---|---|---|---|---|---|
| `trivy-secrets` | any staged file | yes | yes | yes | yes |
| `gitleaks` | any staged file | yes | no | yes | yes |
| `detect-private-key` | any staged file | no | yes | yes | yes |
| `trailing-whitespace`, `end-of-file-fixer`, `check-yaml` | matching files | no | yes | yes | yes |
| `check-json` | `.json` | no | no | yes | yes |
| `check-added-large-files` (over 500 KB), `check-merge-conflict` | any staged file | no | no | no | yes |
| `validate-scan-config` | `scan-config.yaml` | yes | no | no | no |
| `validate-suppressions` | the exceptions file | no | no | no | yes |
| `terraform_fmt` | `.tf` | no | yes | yes | yes |
| `terraform_validate` | `.tf` | no | no | yes | yes |
| `terraform_docs` | `.tf` | no | no | no | yes |
| `trivy-iac-critical` (CRITICAL only) | `.tf` | yes | no | yes | yes |
| `semgrep-csharp` | `.cs` | yes | no | no | no |
| `dotnet-format` | `.cs`, `.csproj` | yes | no | no | no |
| `semgrep-typescript`, `eslint` | `.ts`, `.tsx`, `.js`, `.jsx` | yes | no | no | no |
| `prettier` | TS/JS, `.json`, `.css`, `.scss`, `.md` | yes | no | no | no |
| `sqlfluff` | `.sql` | yes | no | no | no |

At push, for the files that the push changes:

| Hook | Runs for | Lefthook | starter | standard | strict |
|---|---|---|---|---|---|
| `trivy-iac-full` (CRITICAL to LOW) | `.tf` / `.tf.json` | no | no | no | yes |
| `checkov` | `.tf` / `.tf.json` | yes | no | no | no |
| `checkov-strict` | `.tf` / `.tf.json` | no | no | no | yes |
| `tflint` | `.tf` / `.tf.json` | yes | no | yes | yes |
| `dotnet-build` | `.cs`, `.csproj` | yes | no | no | no |

During a merge or a rebase, Lefthook skips all its commit hooks, both secret checks included. Its push hooks do not look for
secrets. For those commits, the scan on GitHub is the check.

The pre-commit templates are for Terraform. To run hooks for application code with pre-commit, add them yourself from
[Local checks, one by one](HOOK-REFERENCE.md#app-code-hooks). `snyk-iac` is a comment in the standard and strict templates.

## What the tier changes in the settings file

Apart from comments, the three `scan-config.yaml` templates differ in one value: `fix_loop.enabled`. The strict template sets it to
`true`. If you want strict only for scanning, set `fix_loop.enabled: false`. The fix loop also needs its own workflow file and secrets, and a
review starts it only on a pull request with the `ai-autofix` label. A person can start it by hand without the label.

Two other settings do not depend on the tier, but matter when you compare files:

- `languages.<name>.enabled` decides which application languages GitHub scans (`csharp`, `typescript`), unless your workflow file has its own
  `languages:` line. It does not stop the local hooks.
- `suppressions.file` names the exceptions file. Nothing reads the other keys under `suppressions`: who must approve and how long an exception lasts
  come from the `settings` part of the exceptions file itself.

Settings files from older releases can also have `blocking_severities`, `severity_levels`, `ci.fail_on`, settings for single tools and
`global.performance`. They are still accepted, but nothing reads them. Each hook has its own fixed limit, and the Terraform
scan on GitHub always counts CRITICAL and HIGH.

## When to move

Move from starter to standard when your team commits through the starter hooks without trouble and is ready for Terraform security checks.
Move from standard to strict when the standard checks pass on most days. There is no fixed time, and nothing moves you by itself.

The next steps are for pre-commit.

## 1. Save your work

Set-up replaces files without asking, and Git is your backup. Commit everything first, and create a branch:

```bash
git status --short
git rev-parse HEAD
git switch -c chore/stricter-tier
```

The first command must print nothing. Write down the commit that the second one prints: you need it if you want to go back.

Also write down which lines you changed yourself in `.pre-commit-config.yaml`, `scan-config.yaml`, `.scanning/configs/`, the
workflow files with their pinned commits, and the Claude Code hooks. You put them back in step 4.

## 2. Take the template of the new tier

The check at the end of set-up accepts only the shipped template. So use the template first, and put your own lines
back later. `$PLATFORM` is your copy of the platform, from [Complete set-up](SETUP-GUIDE.md#3-get-the-release-and-the-scanners), at the
release that your repository already uses:

```bash
TIER=standard   # the new tier: standard or strict
cp "$PLATFORM/templates/$TIER/pre-commit-config.yaml" .pre-commit-config.yaml
```

From starter to standard, the file gets these new hooks:

```yaml
      - id: check-json
```

```yaml
      - id: terraform_validate
```

```yaml
      - id: tflint
        stages: [pre-push]
      - id: gitleaks
        stages: [pre-commit]
      - id: trivy-iac-critical
        stages: [pre-commit]
```

From standard to strict, it gets these. `terraform_docs` needs `terraform-docs` on your computer:

```yaml
      - id: check-added-large-files
        args: ["--maxkb=500"]
      - id: check-merge-conflict
```

```yaml
      - id: terraform_docs
```

```yaml
      - id: trivy-iac-full
        stages: [pre-push]
      - id: checkov-strict
        stages: [pre-push]
      - id: validate-suppressions
        stages: [pre-commit]
```

All hooks of the lower tier stay.

## 3. Run set-up

Use the same options as the first time, with the new tier. For example, for Terraform on AWS:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier "$TIER" --hooks-runner pre-commit
```

- Always write `--hooks-runner pre-commit`. Without it, set-up changes your repository to Lefthook, its default.
- Do not add `--force`. It replaces your `scan-config.yaml`, and it does not replace an existing `.pre-commit-config.yaml`.

The last lines contain `=== SETUP COMPLETE ===`. Set-up also installs its own push hook, `.git/hooks/pre-push`, which scans every
branch and tag that you push.

## 4. Put your own lines back

See what changed, and put back the lines that you want to keep:

```bash
git diff
```

- In `.pre-commit-config.yaml`: your own hooks from other repositories, and your `args`, `exclude` and `files`. Check each of them, because
  [some have another effect here](HOOK-REFERENCE.md#change-the-hooks-in-pre-commit).
- In `.pre-commit-config.yaml` and the workflow files: the full commit SHA in place of the release tag. See
  [Choose and pin a version](VERSION-PINNING.md#pin-the-pre-commit-file).
- In `.scanning/configs/` and the workflow files: your own settings, such as `cloud-provider`.
- `scan-config.yaml` stays as it was. Compare it with `templates/scan-config/<tier>.yaml`, and add what you want.
  `--enable-fix-loop` alone does not change it.

The check in set-up refuses a file with your own lines. So do not run set-up again after this step.

The strict template also has Commitizen, which checks the form of commit messages, as a comment. To use it, remove the comment signs, and run
`pre-commit install --hook-type commit-msg` once in each copy of the repository. Set-up does not install that hook:

```yaml
  # - repo: https://github.com/commitizen-tools/commitizen
  #   rev: a3498aba5e94c9f7c4acb529b5e7eb6df65fd053  # v3.29.1
  #   hooks:
  #     - id: commitizen
  #       stages: [commit-msg]
```

## 5. Test and merge

Stage a real change, commit it and push it. The new hooks appear in the output. Then open a pull request, and merge it after a review.

If a new hook stops this commit or push and you cannot solve the reason now, take the old list of hooks back on your branch. Use
the commit that you wrote down in step 1:

```bash
git restore --source=<commit from step 1> --staged --worktree .pre-commit-config.yaml
```

Then commit and push again. If the new hooks stop your work after the merge, revert the pull request. The next commit then uses the old list
of hooks. In both cases, do not run set-up again: its check refuses a file with your own lines.

## Next step

[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md) again, to see that the new hooks block.
