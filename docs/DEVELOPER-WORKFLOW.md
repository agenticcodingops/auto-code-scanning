# Work with the checks every day

This page says what happens when you commit and push, and what to do when a check stops you. You need a repository where the
local checks are set up: see [Scan on your own computer](QUICK-START-5MIN.md).

The page describes release `v3.2.0`. <!-- x-release-please-version -->

## When you commit

The hooks check the files that you staged. If they find nothing, Git records the commit. If one of them
finds a problem, Git stops the commit and you see the reason.

These are the security checks. The runner, and with pre-commit also the tier, decides which of them you have:

| Hook | What it checks | What blocks the commit |
| ---- | -------------- | --------- |
| `trivy-secrets` | Passwords, API keys and other secrets | Any secret |
| `gitleaks` | Secrets, with other patterns | Any match |
| `trivy-iac-critical` | Terraform settings that are not safe | A CRITICAL finding |
| `semgrep-csharp`, `semgrep-typescript` | C#, and TypeScript or JavaScript | Any finding |
| `eslint` | TypeScript and JavaScript, with the rules of your team | What your ESLint settings call an error |

Except for ESLint, these checks read what you staged, not what is on disk. For Terraform, they also read the other files in the folder,
but report only findings in the files that you changed.

ESLint, the formatters and SQLFluff read the files on disk. So if you correct a file but do not stage it, ESLint can pass although the staged
version still has the error. Stage every correction.

Here a Terraform rule opens the network to every address:

```text
[trivy-iac-critical] Scanning... (1 files in 1 directories)
[trivy-iac-critical]
[trivy-iac-critical]   CRITICAL  AWS-0104  main.tf:6-6
[trivy-iac-critical]     A security group rule should not allow unrestricted egress to any IP address.
[trivy-iac-critical]     Resource: aws_security_group_rule.egress
[trivy-iac-critical]     Fix: Set a more restrictive cidr range
[trivy-iac-critical]
[trivy-iac-critical] FAIL: 1 findings (1 critical, 0 high, 0 medium, 0 low)
```

## When you push

The push checks read exactly the commits that you push, not your working files. For a new branch, they compare with the
main branch of the server.

With Lefthook, `checkov`, `tflint` and a .NET build run at push, in every tier. With pre-commit, the tier decides:

| Hook | What it checks | What blocks the push |
| ---- | -------------- | --------- |
| `checkov` | Terraform, against security policies | What your Checkov settings say |
| `tflint` | Mistakes and bad habits in Terraform | Any issue |
| `dotnet-build` | The C# build, with analysers | A build that fails |
| `trivy-iac-full` | Terraform settings that are not safe | CRITICAL, HIGH, MEDIUM or LOW. You cannot change this in a settings file |
| `checkov-strict` | Terraform, against security policies | CRITICAL or HIGH. [A finding without a severity counts as HIGH](HOOK-REFERENCE.md#checkov-strict) |

The strict template for pre-commit also runs `validate-suppressions` at commit. It blocks if an entry in the
exceptions file is not valid.

## Read the message

The two Trivy checks for Terraform print each finding in this form:

```text
[hook-name]   SEVERITY  RULE  file.tf:first-line-last-line
[hook-name]     What is wrong
[hook-name]     Resource: the Terraform resource
[hook-name]     Fix: how to correct it
```

The severity is CRITICAL, HIGH, MEDIUM or LOW. The rule is the name that you search for, such as `AWS-0104` or
`CKV_AWS_18`. Other hooks print other fields. On macOS and Linux, the Trivy, Checkov and TFLint hooks need `jq` to print the
details.

A message such as `trivy not found; scan incomplete` is not a finding. A tool or a setting is missing. See
[Fix a scanning problem](TROUBLESHOOTING.md).

## Fix the finding

Change the code. In the example above, replace the open address range with a smaller one.

Before:

```hcl
resource "aws_security_group_rule" "egress" {
  type              = "egress"
  from_port         = 443
  to_port           = 443
  protocol          = "tcp"
  cidr_blocks       = ["0.0.0.0/0"]
  security_group_id = "sg-123"
}
```

After:

```hcl
  cidr_blocks       = [var.vpc_cidr]
```

Then stage the file and commit again:

```bash
git add main.tf
git commit -m "fix: restrict security group egress to VPC CIDR"
```

If the finding is a real password or key, also replace it at the service that issued it.

## If the finding is wrong

Follow [Handle a false positive](FALSE-POSITIVES.md). It has the steps for each scanner.

The local checks and the pull request check keep separate exceptions. The exceptions file
(`.scan-suppressions.yaml`, or the path in `suppressions.file`) works for the Terraform scan on GitHub and
for `scripts/scan.py`. The local hooks do not read it when they scan. So an entry there does not unblock a commit or a push.

## If you must skip a check

Skip a check only if the rules of your team allow it. The pull request is still scanned. The
commands use Bash and apply to one command: the next commit runs all the hooks again.

With Lefthook, the default runner, use the names under `pre-commit` in `lefthook.yml`:

```bash
# Skip one hook
LEFTHOOK_EXCLUDE=trivy-iac git commit -m "wip: work in progress"

# Skip several hooks
LEFTHOOK_EXCLUDE=semgrep-typescript,eslint git commit -m "wip: typescript changes"

# Skip all hooks
LEFTHOOK=0 git commit -m "wip: work in progress"
```

All the push checks are one Lefthook command, `scan-push-objects`. So you can skip them only
together: `LEFTHOOK=0 git push`.

With pre-commit, use `SKIP` and the hook names from the [table below](#hook-names):

```bash
SKIP=trivy-iac-critical,terraform_validate git commit -m "wip: terraform changes"
```

In an emergency, this skips every hook, with both runners:

```bash
git commit --no-verify -m "hotfix: production issue"
```

Nothing in your repository reports that the hooks were skipped. Set-up does not install a check for that.

## Old findings

The local checks report only findings in the files that you change. The scan on GitHub reads the whole repository, so it can also show
old problems. Fix them, or record them in a baseline after a review: see
[Exceptions and old findings](SETUP-GUIDE.md#exceptions-and-old-findings). A new or changed finding still shows.

On a pull request, the exceptions and the baseline come from the exact base commit. So a new entry works only
after it is merged.

## Useful commands

| What you want | Command |
| ------------ | ------- |
| See which hooks are installed | Read `lefthook.yml`, or `.pre-commit-config.yaml` with pre-commit |
| Run all commit hooks on what is staged | `lefthook run pre-commit`, or `pre-commit run` |
| Run one hook on what is staged | `lefthook run pre-commit --command semgrep-typescript`, or `pre-commit run trivy-iac-critical` |
| Skip one hook | `LEFTHOOK_EXCLUDE=<name> git commit -m "message"`, or `SKIP=<hook> git commit -m "message"` |
| Skip all hooks | `git commit --no-verify -m "message"` |
| See the last result | `cat .scanning/last-scan.json` |
| Check the exceptions file | `python scripts/validate-suppressions.py .scan-suppressions.yaml --ci` |
| Empty the pre-commit cache | `pre-commit clean` |

If you stage nothing that a hook checks, it does not scan. Do not add `--all-files`: the scanners still read only what is staged, and Lefthook
then also stages your other changes in files that ESLint and Prettier check.

To move the hooks to a newer release, follow [Upgrade to a newer release](UPGRADING.md).

## Hook names

`LEFTHOOK_EXCLUDE` takes the Lefthook name, and `SKIP` takes the hook name. A hook without a Lefthook
name is not in the shipped `lefthook.yml`. [Local checks, one by one](HOOK-REFERENCE.md) describes each hook.

| Hook | Lefthook name | What it runs | When |
| ------- | ------------- | ------------ | ----- |
| `trivy-secrets` | `secret-scan` | Trivy, for secrets | Commit |
| `gitleaks` | `gitleaks` | Gitleaks, for secrets | Commit |
| `trivy-iac-critical` | `trivy-iac` | Trivy for Terraform, CRITICAL only | Commit |
| `semgrep-csharp` | `semgrep-csharp` | Semgrep for C# | Commit |
| `semgrep-typescript` | `semgrep-typescript` | Semgrep for TypeScript and JavaScript | Commit |
| `dotnet-format` | `dotnet-format` | .NET format check | Commit |
| `eslint` | `eslint` | ESLint | Commit |
| `prettier` | `prettier` | Prettier | Commit |
| `sqlfluff` | `sqlfluff` | SQLFluff | Commit |
| `validate-scan-config` | `validate-scan-config` | Check of `scan-config.yaml` | Commit |
| `validate-suppressions` | None | Check of the exceptions file | Commit |
| `trailing-whitespace` | None | Removes spaces at the end of lines | Commit |
| `terraform_fmt` | None | Terraform format | Commit |
| `terraform_validate` | None | Terraform validate | Commit |
| `checkov` | `scan-push-objects` | Checkov | Push |
| `tflint` | `scan-push-objects` | TFLint | Push |
| `dotnet-build` | `scan-push-objects` | .NET build with analysers | Push |
| `trivy-iac-full` | None | Trivy for Terraform, all severities | Push |
| `checkov-strict` | None | Checkov, CRITICAL and HIGH | Push |
| `snyk-iac` | None | Snyk for Terraform (optional) | Push |

## Which files are scanned

| What you staged | What the hooks read |
| ---------------- | ----------------- |
| Only files that are not Terraform | The secret checks read the staged files. The Terraform checks do not run |
| Terraform files | The Terraform checks also read the other files of the module, and report findings in the changed files. The secret checks read the staged files |
| Both | Each check reads its own files, as above |

A Terraform check reads the whole folder because a resource in `main.tf` can use a variable from `variables.tf` or a value
from `locals.tf`. One file alone would give wrong results.

## Next step

[Handle a false positive](FALSE-POSITIVES.md) shows what to do when a finding is wrong.
