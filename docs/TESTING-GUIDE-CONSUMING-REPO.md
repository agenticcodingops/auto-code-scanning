# Test your set-up

This guide proves that your checks block what they should. You make a harmless mistake on purpose, and you see it blocked at commit, at push and
on a pull request.

You need a repository where [Scan on your own computer](QUICK-START-5MIN.md) or
[Complete set-up](SETUP-GUIDE.md) is finished. Use a test repository, or a test branch that you delete afterwards. Never use a real
password or key as test data.

Your repository must name release `v3.1.7` or another exact release or commit SHA, never `@main`. <!-- x-release-please-version -->

A hook that was skipped proves nothing. So check in each test that the scanner ran and which files it read.

## 1. Test the installation and the settings

In the root of your repository, run the verifier from your copy of the platform, with your own runner and tier:

```bash
pwsh -NoProfile -File "$PLATFORM/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier starter
STRICT=1 python scripts/validate-scan-config.py
```

Both end with exit code 0, and the verifier shows no failed checks. Without `STRICT=1`, the second command only gives a warning and
ends with 0 when the schema or a Python package is missing.

In PowerShell, write `$Platform` in place of `$PLATFORM`, and `$env:STRICT = '1'; python scripts/validate-scan-config.py` for the
second command.

## 2. Test a commit

1. Stage a small, clean change to a file in your language, and commit it. The secret checks run, and the
   commit succeeds. With Lefthook, or with pre-commit in the standard or strict tier, a Terraform change also runs `trivy-iac-critical`.
   The starter tier of pre-commit has no such check at commit. For Terraform with that tier, skip the other steps here and test the finding in
   [part 3](#3-test-a-scan-on-demand).
2. Add a finding on purpose. For Terraform, use the first example in
   [Work with the checks every day](DEVELOPER-WORKFLOW.md#fix-the-finding). For application code, see
   [Test application code](#5-test-application-code). Stage it and commit. Git stops the commit, and the
   hook names the file and the rule.
3. Keep the finding staged, and correct the file on disk without staging it. Commit again. The commit is still blocked,
   because the security scanners read what you staged. ESLint, SQLFluff and the formatters read the file on disk.
4. Remove the finding, stage the file and commit. The commit succeeds.

Do not test the secret scan with a well-known sample key. It does not have to match every scanner:
see [the secret scanner evaluation](../archive/SECRET-SCANNER-EVALUATION.md).

## 3. Test a scan on demand

This part is for Terraform. For application code, go to [part 5](#5-test-application-code).

First add a finding on purpose: the first example in [Work with the checks every day](DEVELOPER-WORKFLOW.md#fix-the-finding).
You need not stage it. Then run:

```bash
python scripts/scan.py . --tools trivy --format json
```

You see one JSON document. Messages go to the error output. Exit code 0 means no finding, 1 means findings, and 2 means that a tool failed.
Now you must get 1, and the list `findings` names your file. The same report is in `.scanning/last-scan.json`. Open it now: it holds valid JSON
with the rule and the place of each finding, and no secret value. Then remove the finding and run the command again: it is no longer in the list.

If you have an exceptions file in format 2.0, check it too. An entry that is not valid or has expired gives an error:

```bash
python scripts/validate-suppressions.py .scan-suppressions.yaml --ci
```

## 4. Test a push that stays on your computer

A push check reads the lines that Git sends to it. You can send such a line yourself, so nothing leaves
your computer. First commit a new change to a Terraform file. Then, in PowerShell:

```powershell
$Tip = (git rev-parse HEAD).Trim()
$Transaction = "refs/heads/main $Tip refs/heads/main " + ('0' * 40)
$Transaction | python hooks/pre-push.py --remote origin --hooks checkov,tflint
```

macOS or Linux:

```bash
tip="$(git rev-parse HEAD)"
printf 'refs/heads/main %s refs/heads/main %040d\n' "$tip" 0 |
  python hooks/pre-push.py --remote origin --hooks checkov,tflint
```

The output shows the files and the result of Checkov and TFLint. If the push holds no changed Terraform file, both
scanners pass without scanning, and the test proves nothing.

Now send the same line to the hook that Git uses. It runs the scanners of your runner and tier. If you use
`core.hooksPath`, change the path. In PowerShell, with Git Bash on `PATH`:

```powershell
$PushHook = (git rev-parse --git-path hooks/pre-push).Trim()
$Transaction | bash $PushHook origin local-test
```

macOS or Linux:

```bash
push_hook="$(git rev-parse --git-path hooks/pre-push)"
printf 'refs/heads/main %s refs/heads/main %040d\n' "$tip" 0 |
  bash "$push_hook" origin local-test
```

- Pre-commit in the starter tier has no Terraform security check at push, so nothing runs here.
- A clean change passes if `.scanning/configs/.checkov.yaml` is committed and the TFLint settings outside the repository are there.
- If Git does not know the branches of the server yet, the hook scans all the commits that it can reach.
- `pre-commit run --hook-stage pre-push --all-files` sends no such line, so it does not test this.
- To test a branch that already exists on the server, use its real old SHA in place of the zeros.
  [Local checks, one by one](HOOK-REFERENCE.md) covers a push of more than one branch.

## 5. Test application code

Lefthook has these hooks. The templates for pre-commit do not. With pre-commit, first add the lines for your languages to
`.pre-commit-config.yaml`, as in [this example](VERSION-PINNING.md#pin-the-pre-commit-file). For the C# format check, also add
`- id: dotnet-format`. Otherwise these tests check nothing. The hooks `prettier` and `eslint` block until you have installed the tools and their settings:
see [Prettier](SETUP-GUIDE.md#prettier-for-every-repository-that-uses-lefthook) and [ESLint](SETUP-GUIDE.md#eslint-for-typescript-or-javascript).

1. For JavaScript or TypeScript, stage the file with `eval` from
   [Make the check required, step 4](CI-ONLY.md#4-merge-then-require-the-check). For C#, use a line that a rule
   of Semgrep reports. Commit. The hook `semgrep-typescript` or `semgrep-csharp` blocks the commit.
2. For C#, stage a file with wrong spaces. `dotnet-format` blocks the commit. Check that the output names your solution and your
   `build.working_dir`.
3. For TypeScript, check that ESLint and Prettier use your settings outside the repository: a rule that is only in that
   file must report a mistake.
4. For SQL, check that SQLFluff uses your dialect, macros and templates.

The platform has tests of its own, for people who change it: see [Contributing](../CONTRIBUTING.md).

## 6. Test the scan on GitHub

1. Open a test pull request. On the Checks tab, see that the scan of each language, the secret scan and the
   Terraform jobs ran.
2. If you use code scanning, open it and check that each scan has its own category. In a private repository without
   code scanning, set `upload-sarif: false` in both workflow files, and check that the scans still run.
3. Add a finding on purpose. The check fails, and GitHub does not let you merge. If you can merge, the check is
   not required yet: see [Protect your main branch](consumer-repo-setup-guide.md#branch-protection).
4. Close the pull request without merging it, and delete the branch.

If you use the fix loop, [Let an agent propose a fix](FIX-LOOP.md) has its own test.

## 7. Measure the time

Measure a normal commit and a normal push, not the first ones: the first run downloads data.
[Make slow checks faster](PERFORMANCE-OPTIMIZATION.md) has the targets and the command.

Delete only the test repository or the test branch that you made. Do not remove policy files from your real repository to clean up.

## Next step

[Work with the checks every day](DEVELOPER-WORKFLOW.md).
