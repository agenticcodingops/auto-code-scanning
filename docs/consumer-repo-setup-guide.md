# Look after the set-up

This page is for the person who looks after a repository where the checks already run. First protect your main branch. The other parts
are for later: regular tasks, credentials, and how to remove the checks.

This page describes release `v3.2.0`. <!-- x-release-please-version -->

## Protect your main branch
<a id="branch-protection"></a>

Do this now, if you have not done it. A check that is not required does not stop a merge.

You need administrator access, and one pull request where the checks have already run. In
**Settings > Branches > Branch protection rules** for `main`, require each job of your scans. Take the names from the Checks tab of the pull
request: the name of your own job comes first, for example `code-scan / Secret scan`.

For application code, require:

- `Detect languages`;
- `Semgrep (csharp)`, if C# is on;
- `Semgrep (typescript)`, if TypeScript or JavaScript is on;
- `Secret scan`. Keep `run-secret-scan: true`.

For Terraform, require:

- `Setup Scanning Tools`;
- `Trivy IaC Scan`;
- `Checkov Policy Scan`;
- `TFLint Scan`;
- `Aggregate Results`;
- `Snyk IaC Scan (Optional)`, if you use Snyk.

Keep these rules:

- When you turn on another language, require its check too. A check for one language does not cover another language or the secrets.
- Keep `fail-on-findings: true`. A job that only reports does not block findings.
- Run the scans on every pull request to `main`, without path filters. Otherwise a required check may never run, and the pull request waits.
- Do not require the jobs of the fix loop. They do not run on every pull request.

If results must reach code scanning before a merge, also require `Upload SARIF` for Terraform, and keep
`allow-sarif-upload-errors: false`. A green upload check can still have skipped a missing file, so look at the results too. The jobs for
application code pass even when their upload fails: look at the log of the upload.

If your settings are not on `main` yet, merge them first, as in
[Complete set-up](SETUP-GUIDE.md#8-open-the-first-pull-request-with-the-settings).

## Regular tasks

- After the installation and after each upgrade, [test your set-up](TESTING-GUIDE-CONSUMING-REPO.md). The set-up check alone does not prove that a commit
  is scanned, that GitHub scans each language, or that a merge is blocked.
- Upgrade the copied files and all pins together: see [Upgrade to a newer release](UPGRADING.md).
- For C#, keep `solution` relative to working_dir. For example, use `working_dir: "api"` with `solution: "App.slnx"`, and do not
  repeat `api/` in `solution`. Check both paths when you move a project.

If you use the fix loop:

- Name a person who looks at pull requests with the `needs-human-review` label. That person reads the comment, corrects the problem, and looks at
  `.fix-attempts` before setting it back.
- Replace the push token before it expires.
- Keep the build command in a script in a folder that the fix loop cannot change.

## Credentials for the fix loop

Scanning needs no secrets. The optional fix loop needs two: `AUTOFIX_TOKEN` to push, and `ANTHROPIC_API_KEY` or
`CLAUDE_CODE_OAUTH_TOKEN` for the model. Pass them by name, as in
[Choose and pin a version](VERSION-PINNING.md#pin-the-workflow-files).

- Limit `AUTOFIX_TOKEN` to this one repository, with read and write access to Contents, and give it a short life.
  [Let an agent propose a fix](FIX-LOOP.md#create-the-secrets) says what it is used for.
- Store it with `gh secret set AUTOFIX_TOKEN`, and type the value when the command asks for it. You do not see it on the screen.
- A push with the built-in token of a workflow does not start other workflows. That is why the fix loop needs a token of its own. You can also use
  the token of a GitHub App that you limit in the same way. Such a token has a short life, so renew it and do not store one for long.
- Set-up creates the labels `ai-autofix` and `needs-human-review` only when you turn the fix loop on. The people who can add the first label can start the
  loop. Read [Security model](SECURITY-MODEL.md) before you add the workflow file.

## If you install without set-up

If you copy the files by hand, copy what `scripts/setup-scan-fix.py` copies at your release, not an older list:

- the whole `hooks/` folder with `hooks/lib/`, and `schemas/`;
- every script in the list inside `setup-scan-fix.py`;
- the settings for your cloud, the file of your runner and the workflow files;
- the Claude Code hooks, if you use them.

Then create and check `scan-config.yaml`, prepare the ESLint and Prettier settings outside the repository, track the policy files in Git,
and, for pre-commit, install the push hook. After that, do the checks and the first commit of [Complete set-up](SETUP-GUIDE.md#7-check-the-set-up).
Do not change the shared files: they must be exactly those of the release.

## Remove the set-up
<a id="uninstall"></a>

If you only want to stop the local checks for a while, [pause them](LOCAL-HOOKS-TOGGLE.md). To remove everything, do these steps in this order.

### 1. Remove the required checks

Take the scan checks out of the branch protection rules or rulesets first. Otherwise open pull requests wait for checks that never run
again.

### 2. Remove the local hooks

Work in the root of the repository. With Lefthook:

```bash
lefthook uninstall
```

With pre-commit, also remove the push hook that set-up wrote, and the one that it saved. `pre-commit uninstall` does not remove them.
If you had a push hook of your own before you used pre-commit, it can be in `.git/hooks/pre-push.legacy`. Copy that file to another place first,
because the last command deletes it:

```bash
pre-commit uninstall
hooks_dir="$(git rev-parse --git-path hooks)"
rm -f "$hooks_dir/pre-push" "$hooks_dir/pre-push.pre-commit" "$hooks_dir/pre-push.legacy"
```

Then look in `.git/hooks/`. There must be no `pre-commit` or `pre-push` file that you do not know. If you had a `pre-push` hook of your own
before set-up, restore it from your backup.

### 3. Remove the files

Do this in a pull request, so that somebody reviews it. Read the list before you run the commands, and keep each file that belongs to your
project, for example your own scripts in `hooks/`. If `lefthook.yml` or `.pre-commit-config.yaml` also has hooks of your own, take that file out of
the command, and delete only the entries of this platform:

```bash
git rm -r --ignore-unmatch hooks schemas .scanning/configs scan-config.yaml \
  lefthook.yml .pre-commit-config.yaml \
  .github/workflows/code-security-scan.yml .github/workflows/terraform-scan.yml \
  .github/workflows/autonomous-fix.yml \
  .claude/hooks/posttooluse-scan.ps1 .claude/hooks/posttooluse-scan.sh \
  .claude/hooks/stop-scan.ps1 .claude/hooks/stop-scan.sh
git rm --ignore-unmatch scripts/scan-and-fix.ps1 scripts/scan-and-fix.sh \
  scripts/check-fix-allowlist.py scripts/validate-scan-config.py \
  scripts/render-scan-config.py scripts/scan.py scripts/safe_io.py \
  scripts/scan_policy.py scripts/scan_reports.py scripts/validate-suppressions.py \
  scripts/create-baseline.ps1 scripts/finalize_baseline.py
```

- Set-up wrote `.claude/settings.json` only if you had none. Remove it only if you did not change it.
- Remove `.scan-suppressions.yaml` and `.scan-baseline/` if you created them.
- Remove the lines in `.gitignore` and `.gitattributes` from [step 6 of the set-up](SETUP-GUIDE.md#6-track-the-policy-files).
- Delete the folders `.scanning/` and `.scan-results/`, which Git does not track.

### 4. Remove the secrets and labels of the fix loop

Skip this step if you did not use it. Also cancel the token itself in your GitHub settings:

```bash
gh secret delete AUTOFIX_TOKEN
gh secret delete ANTHROPIC_API_KEY        # or CLAUDE_CODE_OAUTH_TOKEN
gh label delete ai-autofix --yes
gh label delete needs-human-review --yes
```

### 5. Remove the environment variables

Remove the `PATH` entries and the `SCAN_*` variables that you saved. On Windows:

```powershell
foreach ($Name in 'SCAN_TFLINT_CONFIG', 'SCAN_TFLINT_PLUGIN_DIR', 'SCAN_PRETTIER_BIN',
                  'SCAN_PRETTIER_CONFIG', 'SCAN_ESLINT_BIN', 'SCAN_ESLINT_CONFIG') {
    [Environment]::SetEnvironmentVariable($Name, $null, 'User')
}
```

Then open System Properties > Environment Variables, and remove the scanner folders from your user `Path`. On macOS and Linux, delete the lines that
you added to `~/.zprofile` or `~/.profile`.

### 6. Remove the tools

If no other repository uses them, delete your copy of the platform, `~/.local-scanning-tools`,
`~/.config/auto-code-scanning`, and the folders `auto-code-scanning`, `acs-pre-commit` and `acs-semgrep` in `~/.venvs/`.

### 7. Close the alerts

If you want, dismiss or delete the alerts of the scans under Security > Code scanning.

## Report a security problem

If you find a security problem in this platform, report it in private, as [SECURITY.md](../SECURITY.md) says. Do not put details
in a public issue.

## Next step

[Upgrade to a newer release](UPGRADING.md) when one is published.
