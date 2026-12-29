# Migrate an existing scan

This page is for two kinds of readers:

- Your repository has its own copy of a scan or a fix loop in its workflow files and hooks. Follow the steps below. At the end, the repository calls this
  platform instead, and all values of your project are in one file, `scan-config.yaml`.
- You already use this platform and upgrade from version 2 or an early version 3. Go to
  [Notes for older versions](#version-specific-migration-notes).

If the repository has no scan yet, use [Scan on your own computer](QUICK-START-5MIN.md), or
[Scan a Terraform module](TERRAFORM-MODULE-ADOPTION.md).

The current release is `v3.1.7`. <!-- x-release-please-version -->

Before you start the migration, you need:

- a copy of this platform at the release that you want to pin: see
  [Complete set-up](SETUP-GUIDE.md#3-get-the-release-and-the-scanners);
- [the tools](PREREQUISITES.md), with Python 3.11 or newer, PyYAML and `jsonschema`, and Lefthook or pre-commit;
- the GitHub CLI (`gh`), signed in for this repository;
- all your work committed, so that you can review each file that set-up replaces;
- permission to manage the secrets and the branch protection of the repository, and a second person who can review the pull request.

This is what moves:

| What you have now | What you have afterwards |
|---|---|
| A complete fix loop in a workflow file | A small workflow file that calls `autonomous-fix.yml` |
| The list of paths that the loop may change | `fix_loop.allowlist_paths` |
| The list of sensitive paths | `fix_loop.gated_paths`: words that a path must not contain, in upper or lower case |
| The solution, its folder and the build command in a hook or workflow | `languages.<name>.build.solution`, `languages.<name>.build.working_dir` and `fix_loop.build_verify_cmd` |
| A scan of your own that uploads results | A small file that calls `code-security-scan.yml` and, for Terraform, one that calls `reusable-scan.yml` |
| A `lefthook.yml` that starts each tool | A `lefthook.yml` that starts `hooks/dispatcher.sh` |
| The version of the agent action | The version inside the release that you pin |

## 1. Write down what you have

List the workflows, the hooks and the files with fixed values:

```bash
ls .github/workflows/
grep -rln "upload-sarif\|claude-code-action\|allowlist\|semgrep\|trivy" .github/workflows hooks scripts lefthook.yml 2>/dev/null
```

For each file, write down: the paths that the fix loop may change and must never change, the build command, the solution and its folder, the categories in
code scanning, and who may start the loop. You need these values in step 4.

## 2. Create the secrets for the fix loop

Skip this step if you have no fix loop. A person creates the secrets, not a script. See
[which rights the token needs](FIX-LOOP.md#1-create-the-secrets):

```bash
gh secret set AUTOFIX_TOKEN       # fine-grained token, this repository only, Contents read/write
gh secret set ANTHROPIC_API_KEY   # or CLAUDE_CODE_OAUTH_TOKEN
```

If your old loop already has these secrets, you can use them, if the token has only these rights.

## 3. Run set-up

Commit your work first. Set-up replaces files without asking, also without `--force`: `lefthook.yml`, the scanner settings and your workflow files, with settings such
as `upload-sarif: false`, branch names and `cloud-provider`. After the run, compare them with `git diff`, and put your own settings back before you merge.

If you use pre-commit and already have a `.pre-commit-config.yaml`, first move it out of the repository. Set-up keeps an
existing file, and its check fails if a hook of the template is missing or different. Put your own hooks back after the check has passed.

On a new branch, in the root of the repository, run this for Lefthook:

```bash
python /path/to/auto-code-scanning/scripts/setup-scan-fix.py \
  --languages csharp,typescript --tier standard --hooks-runner lefthook --enable-fix-loop
```

If you keep pre-commit, run this instead. The first command would install the hooks of Lefthook:

```bash
python /path/to/auto-code-scanning/scripts/setup-scan-fix.py \
  --languages csharp,typescript --tier standard --hooks-runner pre-commit --enable-fix-loop
```

Use your own languages and tier, and leave out `--enable-fix-loop` if you do not want the loop. For Terraform, add `--cloud-provider aws`, `azure` or
`gcp`. This also turns `terraform` on.

This is what set-up does, in this order:

1. It writes `scan-config.yaml`. An existing file stays, unless you add `--force`.
2. It copies `hooks/`, `schemas/` and twelve shared scripts over files with the same names, and the settings of your cloud into `.scanning/configs/`. The
   scripts are `scan-and-fix.ps1`, `scan-and-fix.sh`, `check-fix-allowlist.py`, `validate-scan-config.py`,
   `render-scan-config.py`, `scan.py`, `safe_io.py`, `scan_policy.py`, `scan_reports.py`, `validate-suppressions.py`,
   `create-baseline.ps1` and `finalize_baseline.py`.
3. It replaces `lefthook.yml` and runs `lefthook install`. With pre-commit, it writes `.pre-commit-config.yaml` if there is none, runs `pre-commit install`, and
   installs its own push hook, which scans every branch and tag that you push.
4. It replaces the four scan hooks in `.claude/hooks/`, and keeps an existing `.claude/settings.json`.
5. It replaces `code-security-scan.yml`, `terraform-scan.yml` (only for Terraform) and `autonomous-fix.yml` (only with the fix loop) in `.github/workflows/`.
6. With the fix loop, it creates the labels and looks for the secrets. It does not see secrets of your organisation.
7. It checks the result, but only if `pwsh` is installed. If you see `verify-scanning.ps1 not run (needs pwsh)`, nothing was checked, even if the last line
   says `SETUP COMPLETE`.

Read `git status` and `git diff` before you go on.

## 4. Put your values into the settings file

Here is a part of `scan-config.yaml` with example paths:

```yaml
languages:
  csharp:
    enabled: true
    # C# solution is relative to working_dir (which is relative to the repository root).
    build: { solution: "Example.slnx", working_dir: "app" }
  typescript:
    enabled: true
    build: { working_dir: "web" }
ci:
  sarif: { category_prefix: "scan-" }
fix_loop:
  enabled: true
  allowlist_paths: ["app/src/", "app/tests/", "web/"]
  gated_paths: ["auth", "payment", "crypto", "security", "identity", "secret", "credential",
                ".github/", ".claude/", "hooks", "lefthook.yml", "scan-and-fix.ps1", "scripts/", ".env", "LICENSE"]
  build_verify_cmd: "cd app && dotnet build Example.slnx --nologo"
```

Keep `fix_loop.claude_code_action_ref` as set-up wrote it. The check accepts only `anthropics/claude-code-action@` with a commit SHA of 40
characters. It is only a copy: the release that you pin decides which version runs.

Check the file:

```bash
STRICT=1 python scripts/validate-scan-config.py scan-config.yaml
```

It prints `VALID`. Without `STRICT=1`, the command only gives a warning and ends with 0 when the schema is missing, so keep it.

On a pull request, the scan and the fix loop read this file from the base branch. If the base branch has no `scan-config.yaml`, the job `Detect languages` fails on your
pull request. If the file is there but a language is off, that language is not scanned. In both cases, merge the reviewed settings first in a pull request of
their own, and then update this branch. See
[Complete set-up](SETUP-GUIDE.md#8-open-the-first-pull-request-with-the-settings).

## 5. Pin the workflow files and check their permissions
<a id="4-pin-the-callers-and-grant-their-permissions"></a>

The copied files name the release that they come from. Replace the tag with [its commit SHA](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to), in
`uses:` and in `scanning-repo-ref` or `scanning_repo_ref`. For the fix loop:

```yaml
jobs:
  fix:
    # Keep the template's `if:` here (see step 6).
    permissions:
      contents: read
      pull-requests: write
      issues: write
      actions: read
    uses: agenticcodingops/auto-code-scanning/.github/workflows/autonomous-fix.yml@<commit-sha> # v3.1.7 x-release-please-version
    with:
      pr_number: ${{ github.event.pull_request.number || github.event.inputs.pr_number }}
      config_path: scan-config.yaml
      scanning_repo_ref: <commit-sha> # v3.1.7 x-release-please-version
    secrets:
      AUTOFIX_TOKEN: ${{ secrets.AUTOFIX_TOKEN }}
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

- Pass only these secrets. Never write `secrets: inherit`: it gives the called workflow every secret of your repository and organisation.
- Keep the four permissions. The called workflow cannot have more than these. Files copied from v2.3.6 or earlier have only `contents: read`.
- In `terraform-scan.yml`, set `cloud-provider` to your cloud. Set-up always writes `aws`, whatever you chose.
- With pre-commit, check `rev:` in `.pre-commit-config.yaml` too, and set it to the same commit.
- If your files come from v2.3.1 or earlier, their versions are wrong: `v2.0.0` in the workflow files, and `v1.0.0` in `rev:`, which does not
  exist. With that `rev:`, every commit fails.
- If you call a fork or a mirror, see [Use a fork or a mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).

## 6. Decide who can start the fix loop

Skip this step if you have no fix loop. The `if:` in `autonomous-fix.yml` decides whose review or review comment can make the loop push. The shipped file accepts a start by hand. It also
accepts a submitted review and a new review comment on a line, if the pull request is not from a fork and has the label `ai-autofix`, and
a listed app or an `OWNER`, `MEMBER` or `COLLABORATOR` wrote the review or the comment. So an app that you list can start the loop with each
review comment.

Compare this with the rule of your old workflow, and change the list of apps. Name each app by its `<app>[bot]` name. Never add `github-actions[bot]`: every workflow
can write with that name, and the called workflow refuses it. Read [Security model](SECURITY-MODEL.md) before you allow more.

Do not merge until you and the reviewer agree that only people and apps that you trust can start it.

## 7. Remove the old copies

- Delete each old workflow that a new file replaces. Keep each call to the platform in a file of its own: see
  [concurrency](REUSABLE-WORKFLOWS.md#concurrency).
- Delete fixed paths and build commands from your own hooks and scripts. They are in `scan-config.yaml` now.
- Delete the path check of your old fix loop, but keep `scripts/check-fix-allowlist.py`, which set-up installed.

## 8. Change the required checks

Open the pull request, and wait until the new scans have run on it. Then change the branch protection, before you merge. In one step, remove the jobs of the workflows that you
delete, and add the new ones. If you remove nothing, the pull request waits for a check that never runs. If you add the new ones only after the merge, there is a time without a required scan.

[Protect your main branch](consumer-repo-setup-guide.md#branch-protection) lists the jobs. Do not require the jobs of the fix loop.

## 9. Review and merge

The reviewer looks at the changes from set-up, the pins and the `if:` of the fix loop. Then merge.

## 10. Check the result
<a id="verify"></a>

- `STRICT=1 python scripts/validate-scan-config.py scan-config.yaml` prints `VALID`.
- A commit on your computer runs the new hooks.
- For Terraform, the summary of the TFLint Scan job names the rules of your cloud: `azurerm`, `aws` or `google`.
- Code scanning shows a separate category for each scan, such as `<prefix>semgrep-csharp`, `<prefix>semgrep-typescript` and
  `<prefix>trivy-secrets`.
- On a test pull request with the label `ai-autofix`, a trusted review starts the fix loop.
- A fix that touches `.github/`, or a path with a protected word such as `auth`, is not pushed. The pull request gets `needs-human-review` and a comment with the reason.

## Undo it
<a id="rollback"></a>

1. Remove the new jobs from the required checks first. Otherwise the pull request in step 3 waits for checks that never run.
2. Decide whether your old fix loop may run again. The revert brings it back, and with the same label and secrets it can push at once. If it must not run, delete the token with
   `gh secret delete AUTOFIX_TOKEN` and also cancel it on GitHub, or leave the old workflow file out of the revert.
   `gh workflow disable` works only after the merge, because it finds only active workflows.
3. Revert the migration in a new pull request: `git revert <squash-commit>`, or `git revert -m 1 <merge-commit>` for a merge commit. Merge it after a review.
4. Add the required checks of the old workflows again. The labels can stay.

## Notes for older versions
<a id="version-specific-migration-notes"></a>

Read these notes if you upgrade from version 2 or an early version 3. Each one says what changed and what you must do. Always take `hooks/`, `scripts/` and `schemas/` together
from the new release, as in [Upgrade to a newer release](UPGRADING.md).

Two terms come back in these notes:

- The base commit is the commit of the target branch, usually `main`, that GitHub records for a run of the pull request. It is already reviewed and merged, so the scan reads its rules from there.
- A fingerprint is the value that starts with `v1:` in a scan report. It names exactly one finding. Any change to the source file changes it.

### Semgrep errors are warnings
<a id="semgrep-hook-parse-errors-are-warnings"></a>

This applies from version 3.2.0. In versions 3.0.0 to 3.1.7, the local `semgrep-csharp` and `semgrep-typescript` hooks block on every error in the report of
Semgrep. From 3.2.0, `PartialParsing`, `Syntax error` and `Internal matching error` are only warnings when they name a file. So a commit can pass although
such a file was scanned only in part, or not at all. Findings and every other error still block.

To keep blocking on these errors, give both hooks `--strict` (`args: [--strict]` in `.pre-commit-config.yaml`). The hook then reports only a tool error, and
`SCAN_ALLOW_TOOL_ERRORS=1` turns the block off. See [Semgrep warnings](HOOK-REFERENCE.md#semgrep-warnings).

### Permissions of your workflow files
<a id="caller-sarif-permissions"></a>

Each file that calls a scan needs `actions: read`, next to `contents: read` and `security-events: write`. The Terraform scan also needs
`pull-requests: write`. The upload jobs always ask for `actions: read`, so a public repository needs it too, and so does a call with `upload-sarif: false`. In a private repository, the upload
also uses it, and without it fails with `Resource not accessible by integration`.

Change this before you upgrade, also in a shared workflow between yours and ours. The files in `templates/workflows/` already have it.

### Comments that were already reviewed
<a id="trusted-base-inline-skip-migration"></a>

A Terraform comment `#checkov:skip=<ID>:<reason>` counts if the same check and the same reason are on the same resource in the same file in the base commit. You do not need an entry in the
exceptions file for it. [Comments in Terraform code](SUPPRESSION-GOVERNANCE.md#comments-in-terraform-code) has the short rule. Take `scripts/scan.py` and
`scripts/scan_policy.py` together from the new release. Keep `allow-inline-checkov-skips` at `false`, its default. With `true`, the scan accepts every such comment: use
that only during a reviewed migration.

These are the exact rules:

- For a module, a comment on the `module` block counts for plain calls and for calls with `for_each` or `count`, if the source is the same fixed text in the base. A fixed remote source can
  approve the block itself, but nothing inside the remote module.
- For a resource inside a local module, every module call on the way to it, with its name and its source, must be the same in the base. If a call is new, has another name or source, or is not
  clear, the finding stays. If two current root modules give the same address, declaration and caller, the finding stays too.
- A remote module, or a source that is calculated, never gets an approval from the base.
- If a file has syntax that the comparison cannot read safely, no comment in that file counts, in the base or now. That is a heredoc inside the `${…}` of a quoted string, and any heredoc
  that contains `${` or `%{`, also when they are escaped. These findings need an entry in the exceptions file.
- Other formats of such comments do not count.

To get the same result on your computer as on GitHub, run `python scripts/scan.py <directory> --policy-root <separate-base-checkout>` with a separate copy of the exact base commit. Without
`--policy-root`, the command reads the comments from `origin/HEAD`, or from `origin/main`. Fetch that branch first: a comment that is no longer there does not count. If there is no such branch, the findings
stay.

### Push scans and the check of the settings file
<a id="push-object-and-staged-config-validation-migration"></a>

Take `hooks/`, `scripts/validate-scan-config.py` and `schemas/` together from the new release.

The push hooks now scan a private copy of what you push, not your working files. [How the hooks read your files](HOOK-REFERENCE.md#at-push) says which commits and files they compare. Keep the branches
of the server up to date in your clone, so that a new branch is compared with the right point. The copy is deleted after the scan. Your files and what you staged are not changed. A push is blocked when:

- the input from Git, the settings or the file of your runner is not valid. The message names the wrong key;
- a required settings file is missing from the pushed commit;
- a pushed object cannot be read, or two paths would be the same file on your system;
- a file that must be scanned is a link or a submodule. For TFLint and the .NET build, that is any link or submodule in the repository.

Track the scanner settings before you upgrade. The push scan needs `.checkov.yaml` in the pushed commit, in `.scanning/configs`. Older guides told you to ignore all of
`.scanning/`. Add the file with `git add --force`, or put the settings in another tracked folder and set `SCAN_CONFIG_DIR` to it. An absolute path must be inside the repository. If the file is missing, the push is
blocked; the hook never uses other rules silently. TFLint is different: it needs its settings outside the repository, as in [Tools outside your repository](#trusted-execution-and-output-migration).

Then change your runner:

- Lefthook: replace the `pre-push` block with the one in `templates/lefthook/lefthook.yml`. It is one command with `use_stdin: true` and without a `glob`. In `--hooks`, name the push hooks
  that you use.
- pre-commit: install its push hook, and then run `python hooks/pre-push.py --install-pre-commit` in the root of the repository. The current set-up does this itself; the old
  `setup-scanning` scripts do not. This hook runs all push scanners of the platform for every branch and tag in the push, and then gives the same input to pre-commit for your other hooks. Run the command again if
  something replaces the push hook. It needs Python and PyYAML. It knows the entries with the address of the platform, and local entries that call the copied
  `hooks/dispatcher.sh`. Your other hooks and your `SKIP` settings still work.

To test by hand, send a real line with four fields to `python hooks/pre-push.py --remote origin --hooks checkov,tflint,dotnet-build`, as in
[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md#4-test-a-push-that-stays-on-your-computer). Without a remote, a new branch is scanned with every commit that it can reach.
`pre-commit run --hook-stage pre-push --all-files` has no such line, and blocks.

Only during a reviewed migration, `SCAN_LEGACY_PUSH_STATE=1` lets a single push hook work in the old way, on your working files. It is off by default, and then says nothing about what you push. Lefthook's
push command and the hook for pre-commit never use it.

The check of `scan-config.yaml` now reads the staged file in the root, also when the file on disk is different. It refuses a link in its place. It needs Python, PyYAML, `jsonschema` and the schema, and blocks if one is missing.
`SCAN_ALLOW_TOOL_ERRORS=1` allows a missing tool, but not a wrong file. A path in `build` must be inside the repository, and a missing solution blocks the build. To pause the push scans, `local_hooks_enabled: false` must be in the pushed commit.

### Move your exceptions to the new format
<a id="scan-policy-and-occurrence-approval-migration"></a>

An exceptions file or a baseline from before format 2.0 has no fingerprints, and the scan does not accept it. An old entry was for a rule in many places. A new one is for one finding, so no script can convert it for you.
You must look at each finding again.

A fingerprint is made from the scanner, the rule, the path in the repository, the resource, the lines and the content of the source file. If the source changes, the entry stops working. Another copy of
the same problem needs an entry of its own. An entry cannot match if the source file or the place is missing. `file_pattern`, if you use it, limits the entry even more.

1. Get the fingerprints from the result of the scan on GitHub. This needs [no local scripts](FALSE-POSITIVES.md#1-get-the-findings-fingerprint). You can also run this on your computer:

   ```bash
   python scripts/scan.py --skip-baseline --skip-suppressions --format json
   ```

   This command runs Checkov and the Trivy check for Terraform, and lists CRITICAL and HIGH. Add `--severity` for other levels. It does not run TFLint or the Trivy secret scan: for those, use the list `findings` in
   `aggregated.json`, in the `aggregated-results` file of a scan on GitHub.
2. Review each finding and its reason, and write the entries as in [Approve an exception](SUPPRESSION-GOVERNANCE.md#registry-format). Use `schema_version: "2.0"`. HIGH and CRITICAL always need
   `approved_by`, also when the entry itself says a lower severity. An exception lasts at most 180 days. The settings in the file can ask for more approvals, but not for fewer.
3. Make a new baseline with `scripts/create-baseline.ps1 -Force`, and read its warnings before you commit the file. If a scanner is not installed, the script skips it and still replaces the baseline, without the entries of that scanner. The same happens
   with TFLint if `SCAN_TFLINT_CONFIG` is not set. With `-Tool tflint`, or if that variable names a missing file, the script stops with an error.
4. Merge the new files into the protected branch. The scan of a pull request reads the choice of languages, the scanner settings, the ignore files, the exceptions and the baseline from the base commit. A scan of a push reads them from the pushed commit.

Install Checkov, Trivy and TFLint outside the repository for step 3, virtual environments included: the script refuses a program inside it, and a link to one. It uses the Checkov settings in `.scanning/configs/.checkov.yaml`, or
in `SCAN_CONFIG_DIR`, and refuses options that run code. If you start it in a folder below the root, it scans that folder, and still writes to `.scan-baseline` in the root. A path that you name yourself starts from the folder where you are.

If you cannot move all entries at once, one of these accepts format 1.0 for a time. Use it only during a reviewed migration, because it is off for a reason:

- `allow-legacy-exceptions: true` in the Terraform workflow file;
- `--allow-legacy-exceptions` for `scan.py`;
- `SCAN_ALLOW_LEGACY_EXCEPTIONS=1` for the hooks.

Approvals, dates and the last day are still checked.

These rules changed at the same time:

- A scanner that fails, a report that is missing or not valid, and a report that cannot be written stop the scan. `fail-on-findings: false` relaxes only the limit on findings. The local compatibility settings do not change the scan on GitHub.
- A Checkov finding without a severity counts as HIGH.
- The lists of checks to skip in your workflow file, and the reviewed settings of the platform for your cloud, still work.
- The scan of application code ignores comments that skip a rule.
- The hooks read the exceptions file that `suppressions.file` names, or `.scan-suppressions.yaml` in the root, as the scan on GitHub does. The copy that set-up downloads is an example, not your active file. The check of
  this file needs Python and PyYAML.
- The helper scripts come from this platform, unless you set `scanning-repository` to a mirror that you reviewed. Pin the workflow and `scanning-repo-ref` to the same commit, and protect your workflow files with a review.

### Tools outside your repository
<a id="trusted-execution-and-output-migration"></a>

Take `hooks/` and `scripts/` together from the new release.

- ESLint and Prettier must now be outside your repository. Set `SCAN_ESLINT_BIN`, `SCAN_ESLINT_CONFIG`, `SCAN_PRETTIER_BIN` and `SCAN_PRETTIER_CONFIG` to absolute paths there. Use ESLint 9 or newer. Install the plug-ins outside too, and
  review these settings like code, because they can run code. Names of plug-ins and the ignore file of Prettier are read from that folder. If a path is missing, the hook blocks, and it refuses extra arguments.
  See [Scan application code](APP-CODE-SCANNING.md#3-set-up-eslint-and-prettier).
- In a repository that you own, `SCAN_TRUST_REPO_CODE=1` brings back the old way, with the tools and settings of the repository. Do not set it when you review code that you do not trust.
- TFLint needs `SCAN_TFLINT_CONFIG`, an absolute path to a reviewed `.hcl` file, and `SCAN_TFLINT_PLUGIN_DIR`, a folder for its plug-ins, both outside the repository. Remove every `plugin_dir` from that file. Copy the file of your cloud from the
  platform, review the sources and versions of the plug-ins, and keep both where contributors cannot change them. A missing file or a failed start blocks. The pre-commit templates now use the TFLint hook of the platform.
- Reports and settings must not be symbolic links, also not a folder above them, or a Windows reparse point. Replace such a link with a real folder before you run set-up or a scan. In PowerShell, a path starts from the folder where you are.
- Set-up needs Python 3.11 or newer and Git from your own package source. It no longer downloads a package manager. The hooks for Bash on Windows also need Python.
- `scripts/scanner-downloads.json` names each scanner download with its SHA-256. The installer checks it, and puts the program in `~/.local-scanning-tools/bin`. Add this folder to your `PATH`.
- The check of YAML files uses the safe loader. If your files have YAML tags of your own, you may need a separate check.
- The shipped files name release tags. Replace each tag with the full commit SHA, and use the same SHA for `scanning-repo-ref` or `scanning_repo_ref`.
- The comment on the pull request has links only to known documentation sites, and leaves out whole rows if it becomes too long.

## Next step

[Upgrade to a newer release](UPGRADING.md) when the next one is published.
