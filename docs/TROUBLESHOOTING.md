# Fix a scanning problem

Do you use only the pull request check? Then start with [Make the check required](CI-ONLY.md#1-read-the-result), which shows how to read a red check. On this
page, these parts are for you: [A pull request check fails](#a-pull-request-check-fails),
[The first pull request fails before the scan](#ci-language-detection-or-the-secret-scan-fails-on-the-first-pull-request),
[The exceptions file is refused](#suppression-validation-errors) and [An upload fails](#ci-sarif-upload-fails).

The other parts are about the checks on your computer. Find your message in this table:

| What you see | Go to |
|---|---|
| `ERROR: trivy not found; scan incomplete`, or the same for another tool | [A tool is not found](#commit-blocked-tool-not-found) |
| `must resolve outside the destination repository`, or `rejected inside checkout` | [A tool is inside your repository](#a-tool-is-inside-your-repository) |
| `Set SCAN_PRETTIER_BIN ...`, `Set SCAN_ESLINT_BIN ...` or `Trusted tool/config missing` | [A settings file is not set](#commit-blocked-trusted-config-not-set) |
| `[eslint] PASS` at once on Windows, although the file has an error | [ESLint or Prettier does nothing](#windows-eslint-or-prettier-passes-but-did-nothing) |
| A commit works in one terminal, and fails in another program | [It fails in another program](#commit-works-in-one-terminal-but-fails-elsewhere) |
| `Python is required ...`, or `No module named 'yaml'` | [A Python error](#commit-blocked-python-errors) |
| A push is blocked, or is not scanned at all | [A push is blocked](#push-blocked) |
| `FAIL: 1 findings ...` | [A finding blocks you](#commit-or-push-blocked-by-a-finding) |
| `V-003`, `V-007` or another code that starts with `V-` | [The exceptions file is refused](#suppression-validation-errors) |
| `SETUP COMPLETED WITH ERRORS` | [Set-up reports an error](#setup-verification-output) |
| `Resource not accessible by integration` | [An upload fails](#ci-sarif-upload-fails) |

Two facts explain most problems:

- You run set-up from your copy of the platform, not from your repository. In the root of your repository, the command is
  `python <platform-clone>/scripts/setup-scan-fix.py`. Commit your work first: [set-up replaces files](SETUP-GUIDE.md#5-commit-your-work-then-run-set-up) at each run, without asking. Set-up copies the hooks, the schemas and some shared scripts into your repository, but not the scripts for set-up and for the check. Run
  those from [your copy of the platform](SETUP-GUIDE.md#3-get-the-release-and-the-scanners).
- If a scan cannot finish, the hook blocks. A missing tool, a missing settings file or an error in a scanner stops the commit or the push. In a few cases the hook only warns: Snyk without a sign-in,
  the .NET hooks when there is no solution (a push without one can still be blocked), a staged file that `trivy-secrets` cannot read, some errors of Semgrep from version 3.2.0,
  and files that ESLint or Prettier did not select. See [Exit codes](HOOK-REFERENCE.md#exit-codes).
  `SCAN_ALLOW_TOOL_ERRORS=1` turns tool errors into warnings. Use it only to try something on your own computer.

In the commands, `$Platform` (PowerShell) or `$PLATFORM` (Bash) is the folder of your copy of the platform.

## A tool is not found
<a id="commit-blocked-tool-not-found"></a>

You see `[<hook>] ERROR: trivy not found; scan incomplete`, or the same for `gitleaks`, `checkov`, `tflint`, `semgrep`, `dotnet` or `sqlfluff`.

The hook needs this tool, and it is not on your `PATH`. With Lefthook, `trivy-secrets` and `gitleaks` run at every commit, except during a merge or a rebase: then Lefthook skips all
commit hooks, and only the scan on GitHub looks for secrets. Other hooks run when you stage a file that they check.
[Tools to install first](PREREQUISITES.md) shows which hook needs which tool.

1. Install the scanners from your copy of the platform:

   ```bash
   python "$PLATFORM/scripts/install-scanner.py" trivy
   python "$PLATFORM/scripts/install-scanner.py" tflint
   python "$PLATFORM/scripts/install-scanner.py" gitleaks
   ```

   They go into `~/.local-scanning-tools/bin`. Install Checkov into the Python environment for the scanners, with `python -m pip install checkov==3.4.5`. If you commit files of these types, also install
   the .NET SDK, SQLFluff or Semgrep. Semgrep needs an environment of its own: see
   [Python environments](SETUP-GUIDE.md#python-environments).
2. Put that environment and `~/.local-scanning-tools/bin` on your `PATH`, and
   [keep the settings](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients).
3. Check the versions. The oldest versions that work are trivy>=0.48.0, checkov>=3.0.0, tflint>=0.50.0 and pre-commit>=3.2.0. The installer gives you exact, newer ones.

   ```bash
   trivy --version
   checkov --version
   tflint --version
   gitleaks version
   ```

## A tool is inside your repository

You see `... must resolve outside the destination repository`, or that a tool is `rejected inside checkout`.

The tool or the Python environment is inside the repository that you scan. The hooks refuse it, because the files of the repository could replace it. Move it out of the repository, and put the new folder on
your `PATH`. Do not use `SCAN_ALLOW_TOOL_ERRORS` for this.

## A settings file is not set
<a id="commit-blocked-trusted-config-not-set"></a>

You see `Set SCAN_PRETTIER_BIN and SCAN_PRETTIER_CONFIG to external trusted paths`, `Set SCAN_ESLINT_BIN and SCAN_ESLINT_CONFIG ...`, or `Trusted tool/config missing`.

With Lefthook, Prettier formats each staged TypeScript, JavaScript, JSON, CSS, SCSS or Markdown file, and ESLint checks TypeScript and JavaScript. This is so in every repository, also with only Terraform, because
`lefthook.yml` is the same for all tiers. Set-up itself adds JSON files, so you can meet this at your first commit.

Install Prettier outside the repository, and ESLint too if you have TypeScript. Then set the variables, as in
[Complete set-up](SETUP-GUIDE.md#4-add-the-settings-files-outside-your-repository), and
[keep the settings](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients). If you do not want your files formatted, use pre-commit, which does not run Prettier.

## ESLint or Prettier does nothing on Windows
<a id="windows-eslint-or-prettier-passes-but-did-nothing"></a>

You see `[eslint] PASS` or `[prettier] PASS` at once, although the file has an error. From version 3.2.0, the hook stops instead and says `Windows cannot run '...'; scan incomplete.`

`SCAN_ESLINT_BIN` or `SCAN_PRETTIER_BIN` names the file without an ending, such as `node_modules/.bin/eslint`. Windows cannot run that file. In version 3.1.7 and earlier, the hook reports a pass before the tool
has run.

Name the file that ends in `.cmd`, also when you set the variable in Git Bash. Then commit a file with an error on purpose, and check that the hook blocks it.

## It works in one terminal but not in another program
<a id="commit-works-in-one-terminal-but-fails-elsewhere"></a>

A commit passes in the terminal where you ran set-up. In a new terminal, an editor or a Git program it fails with `not found` or `Set SCAN_...`.

Settings made with `export` or `$env:` last only for that one terminal. Save `PATH` and the `SCAN_*` variables for your user account, and start the program again:
[keep the settings](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients). On macOS, a program that you start from the Dock or from Finder does not read `~/.zprofile`. Start it from a
terminal.

If it still fails, look for one of these causes:
<a id="hooks-fail-in-an-ide-or-gui-git-client"></a>

- Windows finds the wrong `bash`. The hooks need Git Bash 4.4 or later. If the program finds `C:\Windows\System32\bash.exe` first, that is WSL. Put the `usr\bin` or `bin` folder of Git for Windows earlier on `PATH`,
  or let the program use the Git of your system.
- The program brings its own Git, with few settings. Let it use the Git of your system.
- `python` is another program than you expect. The hooks use the first `python`, `python3` or `py` on `PATH`. It must be 3.11 or later, with PyYAML and jsonschema. In the same program, run
  `python -E -P -c "import yaml, jsonschema"`: it must print nothing.

## A Python error
<a id="commit-blocked-python-errors"></a>

You see `Python is required for index snapshots`, `Python is required to read scan-config.yaml`, or `ModuleNotFoundError: No module named 'yaml'`.

The first Python on your `PATH` is too old, or has no PyYAML or jsonschema. The hooks need Python 3.11 or newer.

Put [the environment for the scanners](SETUP-GUIDE.md#python-environments) first on `PATH`. It has `PyYAML==6.0.3` and `jsonschema==4.26.0`. Keep pre-commit in another environment: together with
Checkov and the other packages, the installation can fail, because they need different versions of `packaging`. On Windows, if the Python of the system comes first, install the two packages there too.

## A push is blocked
<a id="push-blocked"></a>

### The Checkov settings are missing

You see `checkov requires tracked .scanning/configs/.checkov.yaml; no fallback policy is allowed`.

Commit that file. The push scan reads it from the commit that you push, not from your disk. If your `.gitignore` leaves out `.scanning/`, use the rules in
[Track the policy files](SETUP-GUIDE.md#6-track-the-policy-files), or add the file with `git add -f .scanning/configs/.checkov.yaml`.

### The TFLint settings are missing

You see `SCAN_TFLINT_CONFIG must name a trusted external config`, `Set SCAN_TFLINT_PLUGIN_DIR to an external plugin cache`, or `Remove plugin_dir from the trusted config`.

Put the TFLint settings outside your repository and set both variables, as in [TFLint for Terraform](SETUP-GUIDE.md#tflint-for-terraform). The file must not contain `plugin_dir`.

### Nothing is scanned at push with pre-commit

A push passes without a scan, or the check of set-up reports `pre-commit pre-push hook NOT installed`.

Set-up writes a script of its own to `.git/hooks/pre-push`. It scans every branch and tag in the push, and then starts the hook of pre-commit, which it saved as `.git/hooks/pre-push.pre-commit`. If someone runs
`pre-commit install --hook-type pre-push`, the script is replaced by a hook that does not scan what you push.

In the root of your repository, install the script again:

```bash
python hooks/pre-push.py --install-pre-commit
```

Do not run `pre-commit install --hook-type pre-push` after this. If the command says `Original pre-push runner is missing`, first bring back `.git/hooks/pre-push.pre-commit`. For example, run
`pre-commit install --hook-type pre-push` once, before the command above. Then run the command again.

`pre-commit run --hook-stage pre-push --all-files` always blocks, because there is no push. To test, push, or
[test a push that stays on your computer](TESTING-GUIDE-CONSUMING-REPO.md#4-test-a-push-that-stays-on-your-computer).

### Bash is missing or too old

You see `Bash is required for the hook runner`, or a message about the version of Bash.

Install Bash 4.4 or later. On Windows, use Git Bash. On macOS, run `brew install bash`, and put `$(brew --prefix bash)/bin` first on `PATH`.

## A finding blocks you
<a id="commit-or-push-blocked-by-a-finding"></a>

You see lines like these:

```text
[trivy-secrets] Scanning... (3 staged files)
[trivy-secrets]   CRITICAL  aws-access-key-id  config/settings.json:4-4
[trivy-secrets]     AWS Access Key ID
[trivy-secrets] FAIL: 1 findings (1 critical, 0 high, 0 medium, 0 low)
```

Remove the secret or correct the setting, stage the change, and commit again. If the secret was real, replace it at the service that issued it: it can already be in another commit or on another computer.

If the finding is wrong, follow [Handle a false positive](FALSE-POSITIVES.md). An entry in the exceptions file does not unblock a local hook.

If you see only the numbers and not the findings, install `jq`. The hooks for Bash need it to print the lines.

## A pull request check fails

For a red check, find the finding or the error as in [Make the check required](CI-ONLY.md#1-read-the-result). If the finding is wrong, follow
[Handle a false positive](FALSE-POSITIVES.md).

If the exception is already in the pull request and the check is still red, that is normal: the check reads exceptions from the base branch, and a new run of the same check keeps the old base commit.
[Merge the exception first](FALSE-POSITIVES.md#merge-the-exception-first) in a pull request of its own, then update your branch from the base branch.

## The first pull request fails before the scan
<a id="ci-language-detection-or-the-secret-scan-fails-on-the-first-pull-request"></a>

`Detect languages` or the secret scan fails on the pull request that adds the scan.

The scan reads `scan-config.yaml` from the base commit of the pull request. At the first pull request, the base has no such file. Merge the reviewed `scan-config.yaml` and the scanner settings first, without the workflow files. Then add
the workflow files in a second pull request. [Complete set-up](SETUP-GUIDE.md#8-open-the-first-pull-request-with-the-settings) has the steps, and the
[example repositories](../examples/) show the result.

## The exceptions file is refused
<a id="suppression-validation-errors"></a>

`validate-suppressions` or the scan on GitHub fails with a code such as `V-003`. The file `.scan-suppressions.yaml` needs `schema_version: '2.0'`, and each entry under `trivy_suppressions`,
`checkov_suppressions` or `tflint_suppressions` must be complete:

| Code | What to do |
|---|---|
| `V-002` | Write `schema_version: '2.0'`. For a file in the older format, see [Move your exceptions to the new format](CONSUMER-MIGRATION.md#scan-policy-and-occurrence-approval-migration) |
| `V-003` | Add the missing field. An entry needs `rule_id`, `tool`, `reason`, `owner`, `severity`, `approved_date` and `expires_date`, with dates as `YYYY-MM-DD` |
| `V-006` | If the message says `EXPIRED`, correct the finding and remove the entry, or get a new approval with new dates. If it says `exceeds max`, choose an earlier last day: at most 180 days after the approval, or fewer if `max_expiry_days` in the file says so |
| `V-007` | Add `approved_by`. CRITICAL and HIGH always need it, and so does each level in `settings.require_security_approval` |
| `V-009` | Copy the `rule_id` from the scan report: it does not have the form that the tool uses. Version 3.1.7 and earlier also refuse correct Trivy IDs such as `AWS-0107`. [Upgrade](UPGRADING.md) to 3.2.0 or later, or record [that finding in the baseline](FALSE-POSITIVES.md#trivy-terraform-findings) |
| `V-010` | Copy the `fingerprint` from a new scan report. It starts with `v1:` and names exactly one finding |

Take the fingerprint from [the result of the scan on GitHub](FALSE-POSITIVES.md#1-get-the-findings-fingerprint), or from the local scripts:

```bash
python scripts/scan.py . --skip-baseline --skip-suppressions --format json
```

Then check the file in the root of your repository:

```bash
python scripts/validate-suppressions.py .scan-suppressions.yaml
python scripts/validate-suppressions.py --strict .scan-suppressions.yaml
```

[Approve an exception](SUPPRESSION-GOVERNANCE.md) has the complete format.

## Set-up reports an error
<a id="setup-verification-output"></a>

At the end, set-up runs `scripts/verify-scanning.ps1` from your copy of the platform. If `pwsh` is not installed, set-up skips this check, and can still print `SETUP COMPLETE`. The check must end with 0 and without a failed line. A missing `.trivyignore` is only a
warning.

If set-up prints `SETUP COMPLETED WITH ERRORS`, run the check yourself in the root of your repository, with your runner and tier:

```powershell
pwsh -NoProfile -File "$Platform/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier standard
```

These messages are common:

- `Checkov NOT FOUND`, `tflint NOT FOUND`, `Terraform NOT FOUND` or `Trusted external tflint configuration NOT FOUND`, in a repository without Terraform. The check leaves these tools out only if `scan-config.yaml` turns Terraform off and another language on, and if there is
  no `.tf` or `.tf.json` file on your disk that Git does not ignore, in the index, in `HEAD`, in a local branch or in a tag. The line `Terraform remains in scope` says which of these is not so. Correct that, or
  [install the tools](SETUP-GUIDE.md#2-install-the-tools) and [add the settings](SETUP-GUIDE.md#tflint-for-terraform).
- `Cannot verify template hooks`. The check compares your `lefthook.yml` or `.pre-commit-config.yaml` with the shipped file, and they must be the same. Run it before you change the file, or before you replace the tag in `rev:` with a SHA. Review your own changes after it.
- `lefthook pre-commit hook NOT installed`. Run `lefthook install` in the root of the repository.

If a script of yours starts the check, let it run to the end and keep its exit code. In PowerShell, keep `-Wait` in `Select-Object -First 30 -Wait`, and read `$LASTEXITCODE` directly after it. In Bash, turn on `pipefail`, and save the value from
`PIPESTATUS` before the next command. A program that stops reading too early can end the check before it reports an error.

## An upload fails
<a id="ci-sarif-upload-fails"></a>

An upload step fails with `Resource not accessible by integration`, or with another error about a permission.

Your workflow file does not give a permission that the scan asks for. A shared workflow cannot have more than the file that calls it. Every file on the way needs `contents: read`, `actions: read` and
`security-events: write`. The file for Terraform also needs `pull-requests: write` for its comment. Copy the `permissions:` block from `templates/workflows/`, as in
[Complete set-up](SETUP-GUIDE.md#permissions). Keep `actions: read` also when uploads are off, because the jobs always ask for it.

If a private repository has the right permissions and the upload still fails, code scanning is off or not part of its plan. Set `upload-sarif: false` in both workflow files. The scans still run, and can still fail the
pull request.

```yaml
jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<full-sha> # v3.2.0 x-release-please-version
    with:
      cloud-provider: aws
      scanning-repo-ref: <full-sha>
      upload-sarif: false
```

The Terraform scan makes a report shorter before the upload if it is over 25 MiB or has more than 5,000 results. Each run in the report keeps its 5,000 most severe results and gets one result named
`scan-truncation-warning`. A report can still be over 25 MiB after that.

## Problems on Windows
<a id="windows"></a>

- Use PowerShell 7 (`pwsh`) for set-up and for the check, not Windows PowerShell 5.1. If `pwsh` is installed, the hooks also run in it.
- The hooks start with `-ExecutionPolicy Bypass`. If a script of your own is blocked, run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`. You do not need administrator rights. A policy of your
  organisation can overrule it.
- `$'\r': command not found` means that a shell file has Windows line endings. Add the `.gitattributes` rules from [Track the policy files](SETUP-GUIDE.md#6-track-the-policy-files) before you stage files, and clone with
  `git -c core.autocrlf=false clone ...`.
- `scripts/install-scanner.py` supports Windows only on x64, not on ARM64.
- If Trivy says that its database is locked, two Trivy programs used the cache at the same time. The hooks try again once, after two seconds. If it happens again, check that no other Trivy runs, then run `trivy clean --all` and try again.

## See more detail
<a id="getting-more-detail"></a>

1. Stage your files, and run every commit hook without a commit: `lefthook run pre-commit`, or `pre-commit run`. If you stage nothing that a hook checks, it does not
   scan. ESLint, Prettier and SQLFluff take the names of the staged files, but read the files on disk, so changes that you did not stage count too. Do not add `--all-files`:
   Lefthook then also stages your other changes.
2. Read `.scanning/last-scan.json`. The last hook that wrote a report made it. For most hooks, it has [only the numbers](HOOK-REFERENCE.md#the-report-file).
3. With pre-commit, read `~/.cache/pre-commit/pre-commit.log`.
4. See what each hook does, and its exit codes, in [Local checks, one by one](HOOK-REFERENCE.md).

If you think that you found a security problem in the platform itself, do not open a public issue. Follow [SECURITY.md](../SECURITY.md).

## Next step

Go back to the page that you came from, and repeat the step that failed.
