# Runbook: Migrate an Inline Scan or Fix Loop to the Platform

Some repositories copied the scan or fix-loop logic into their own workflow and hook
files. This runbook replaces those copies with pinned calls to this platform, and moves
the project-specific values into one file, `scan-config.yaml`.

The current release is `v3.1.7`. <!-- x-release-please-version -->

Code is referred to by function, job and step names, which do not move between
releases. Workflow files are under `.github/workflows/`. If you are upgrading an
existing v2 or early-v3 installation rather than replacing inline copies, read
[Version-specific migration notes](#version-specific-migration-notes) at the end.

## Purpose

After the migration the repository keeps `scan-config.yaml` and a few thin caller
workflows. The hardened logic (separate analysis, verification and publication, the path gate, the secret re-scan,
the iteration cap) comes from the platform at a pinned release, so a fix to it reaches
the repository through one pin change.

## When to use

- The repository has its own copy of a fix-loop workflow, a scan workflow, or hooks with
  hard-coded paths, solution names or build commands.
- For a repository with no scan yet, use
  [Getting started](SETUP-GUIDE.md) or, for a Terraform
  module, [TERRAFORM-MODULE-ADOPTION.md](TERRAFORM-MODULE-ADOPTION.md).

## Prerequisites

- A clone of this platform, checked out at the release you will pin
  (`git checkout vX.Y.Z`). `setup-scan-fix.py` copies files from the clone it runs from
  (`PLATFORM_ROOT` in `scripts/setup-scan-fix.py`).
- The tools in [Prerequisites](PREREQUISITES.md), including Python 3.11 or newer with
  PyYAML and `jsonschema`, and `gh` authenticated against the repository. `gh` creates
  the labels and checks the secrets (the fix-loop step of `main()` in
  `scripts/setup-scan-fix.py`).
- Lefthook or pre-commit, for the local hooks.
- A clean working tree in the repository, so you can review every file the setup
  overwrites.
- A second maintainer to review the pull request.

Roles: the **Operator** is the maintainer doing the migration. The **Reviewer** approves
the pull request. **CI** is GitHub Actions.

## What moves where

| Inline today | After the migration | Source |
|---|---|---|
| A full fix-loop workflow in the repository | A thin caller that `uses:` `autonomous-fix.yml` at a pinned release | `templates/fix-loop/autonomous-fix.yml` |
| Fix-loop allowlist written into the workflow | `fix_loop.allowlist_paths` | `autonomous-fix.yml`: `Safety gate (allowlist + gated paths from TRUSTED base config)` step |
| Sensitive-path denylist written into the workflow | `fix_loop.gated_paths` (case-insensitive substrings) | `scripts/check-fix-allowlist.py` (module docstring) |
| Solution path, working directory and build command in hooks or the workflow | `languages.<lang>.build.solution`, `languages.<lang>.build.working_dir` and `fix_loop.build_verify_cmd` | `templates/scan-config/standard.yaml` |
| A bespoke SARIF-uploading scan workflow | A caller of `code-security-scan.yml` and, for Terraform, of `reusable-scan.yml` | `templates/workflows/` |
| `lefthook.yml` calling each tool directly | `lefthook.yml` calling `hooks/dispatcher.sh` | `templates/lefthook/lefthook.yml` |
| An action pin maintained by hand in the fix loop | The pin inside the platform's `autonomous-fix.yml` (`Run Claude Code (FIX-ONLY)` step). `fix_loop.claude_code_action_ref` mirrors it but is not read at run time | [VERSION-PINNING.md](VERSION-PINNING.md#the-centralized-claude-code-action-pin-layer-b) |

## Steps

### 1. List what the repository has copied

- **Who:** Operator
- **Operator STOP:** no

Find the inline workflows, hooks and their hard-coded values:

```bash
ls .github/workflows/
grep -rln "upload-sarif\|claude-code-action\|allowlist\|semgrep\|trivy" .github/workflows hooks scripts lefthook.yml 2>/dev/null
```

Write down, for each file: the paths the fix loop may edit, the paths it must never edit,
the build command, the solution file and its directory, the SARIF categories, and who is
allowed to trigger the fix loop. You will need each value in step 3.

### 2. Run the setup from the release you will pin

- **Who:** Operator
- **Operator STOP:** no

If the repository already has a `.pre-commit-config.yaml` and you keep pre-commit, move that
file out of the repository first. Setup keeps an existing file, and its verification fails
when a hook of the tier template is missing or has another `rev:` or other settings
(`scripts/verify-setup-hooks.py`). Put your own hooks and settings back after the
verification passes. Use the second command below: the first one
installs Lefthook's Git hooks instead of yours.

From the repository root, on a new branch:

```bash
python /path/to/auto-code-scanning/scripts/setup-scan-fix.py \
  --languages csharp,typescript --tier standard --hooks-runner lefthook --enable-fix-loop
```

If you keep pre-commit, run this one instead:

```bash
python /path/to/auto-code-scanning/scripts/setup-scan-fix.py \
  --languages csharp,typescript --tier standard --hooks-runner pre-commit --enable-fix-loop
```

Use your own languages and tier. Add `--cloud-provider aws|azure|gcp` for Terraform. The
flag adds `terraform` to the languages and selects which `configs/<provider>/` files are
copied to `.scanning/configs/` (AWS when no provider is given). It does not change the
caller: the copied `terraform-scan.yml` always says `cloud-provider: "aws"`, which loads
the AWS TFLint ruleset in CI. Step 4 tells you to change it. The steps of `main()` in
`scripts/setup-scan-fix.py`, in order:

- **scan-config.yaml:** writes it from the tier template with
  `scripts/render-scan-config.py`, but leaves an existing one unless you pass `--force`;
- **Vendoring:** copies `hooks/` (with `hooks/lib/`), `schemas/` and twelve shared
  scripts (`scan-and-fix.ps1`, `scan-and-fix.sh`, `check-fix-allowlist.py`,
  `validate-scan-config.py`, `render-scan-config.py`, `scan.py`, `safe_io.py`,
  `scan_policy.py`, `scan_reports.py`, `validate-suppressions.py`, `create-baseline.ps1`,
  `finalize_baseline.py`) over any files with the same names, and copies every file in
  `configs/<provider>/` to `.scanning/configs/`;
- **Runner:** overwrites `lefthook.yml` with the template and runs `lefthook install`, or
  writes `.pre-commit-config.yaml` only if it does not exist, runs `pre-commit install`
  and installs the push transaction adapter (the `.git/hooks/pre-push` script that
  scans every pushed ref; see [Getting started](SETUP-GUIDE.md#5-install-local-hooks));
- **Editor bundle:** keeps an existing `.claude/settings.json`, and overwrites the four
  scan hooks in `.claude/hooks/`;
- **Callers:** overwrites `code-security-scan.yml`, `terraform-scan.yml` (Terraform only)
  and `autonomous-fix.yml` (fix loop only) in `.github/workflows/` with the caller
  templates;
- **Fix loop:** with `--enable-fix-loop`, creates the labels and checks the secrets;
- **Verify:** runs `scripts/verify-scanning.ps1` from the platform clone, but only when
  `pwsh` is installed. If setup prints `verify-scanning.ps1 not run (needs pwsh)`, nothing
  was verified, even though setup ends with `SETUP COMPLETE`.

Review `git status` and `git diff` before you go on.

### 3. Put the project values into `scan-config.yaml`

- **Who:** Operator
- **Operator STOP:** no

Set the values from step 1. An excerpt with example paths:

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

Keep `fix_loop.claude_code_action_ref` as the template wrote it. The schema accepts only
`anthropics/claude-code-action@` followed by a 40-character lowercase commit SHA
(`$defs.fix_loop` in `schemas/scan-config.schema.json`). A bare SHA or a tag is rejected.
The workflow does not read this value; the action version comes with the platform
release you pin. Then validate with the copy setup installed in the consumer:

```bash
STRICT=1 python scripts/validate-scan-config.py scan-config.yaml
```

Setup copies `schemas/` alongside the validator, so it finds the schema in your repository.
If the schema is later removed, without `STRICT=1` the validator prints a warning and exits
0 instead of validating (the `schema_path is None` branch in `main()` of
`scripts/validate-scan-config.py`).

The fix loop reads this file from the pull request's base commit, or from the default
branch on a manual dispatch. It never reads it from the pull request head (the `config`
job of `autonomous-fix.yml`). Your changes take effect for the fix loop only after they
merge.

The code scan also reads its languages from the pull request's base commit, unless the
caller sets `languages` (the `detect` job of `code-security-scan.yml`). If the base branch
has no `scan-config.yaml`, `Detect languages` fails on the migration pull request and the
jobs that need it do not run. If the file is there but does not enable a language, that
language is not scanned. In either case, merge the reviewed `scan-config.yaml` in a separate
pull request first, then rebase this branch, as in
[Getting started](SETUP-GUIDE.md#6-configure-ci-callers).

### 4. Pin the callers and grant their permissions

- **Who:** Operator
- **Operator STOP:** no

The caller templates pin the release they ship in, and release-please moves those pins at
each release (the lines that carry the release-please version marker comment in
`templates/workflows/` and `templates/fix-loop/autonomous-fix.yml`). Releases up to and including v2.3.1 pinned
`v2.0.0` there. Check that every pin is the release you checked out in the
prerequisites, and pin the commit its tag points to, as in
[VERSION-PINNING.md](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to). For the
fix-loop caller:

```yaml
jobs:
  fix:
    # Keep the template's `if:` here (see step 5).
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

Find `<commit-sha>` as in
[BUMP-THE-SCAN.md](BUMP-THE-SCAN.md#2-find-the-commit-of-the-target-release). Pass only
the secrets the workflow declares (`on.workflow_call.secrets` in `autonomous-fix.yml`); never `secrets: inherit`,
which hands the called workflow every secret of your repository and organisation.

The example calls the published platform. For a fork or mirror, also set
`scanning_repo`; see [Calling a fork or mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).
The current template grants the four permissions above on its `fix` job.
Callers copied from v2.3.6 or earlier grant only `contents: read` by default; add all
four grants under `jobs.fix.permissions` when migrating those callers. These grants
are the called workflow's permission ceiling; see
[REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md#autonomous-fixyml). For the scan callers,
move `uses:` and `scanning-repo-ref` together as in [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md).
In `terraform-scan.yml`, also set `cloud-provider` to your provider (`aws`, `azure` or
`gcp`).

With `--hooks-runner pre-commit`, the setup writes `.pre-commit-config.yaml` from
`templates/<tier>/pre-commit-config.yaml` when the file does not exist yet. Those
templates pin the `auto-code-scanning` hooks at the release they ship in (the `rev:`
that carries the release-please version marker comment).
Releases up to and including v2.3.1 pinned `rev: v1.0.0`, which is no tag or branch, so
pre-commit could not fetch the hooks and every commit through it failed, this migration's
included. In the same commit as the workflow pins, check that `rev:` is the release you
checked out, or set it to that release's commit SHA. If you call a fork or mirror, its push
hooks need `repo: local` entries; see
[Calling a fork or mirror](VERSION-PINNING.md#calling-a-fork-or-mirror). If an existing `.pre-commit-config.yaml` already lists
`auto-code-scanning`, move its `rev:` the same way.

### 5. Check who can start the fix loop

- **Who:** Operator and Reviewer
- **Operator STOP:** yes. Do not merge until both agree the caller's `if:` admits only
  the people and bots you trust.

The caller's `if:` is the privilege boundary: it decides whose review or comment can make
the loop push with `AUTOFIX_TOKEN` (the `if:` of the `fix` job in
`templates/fix-loop/autonomous-fix.yml`). The template admits a manual dispatch, or a non-fork pull request with the `ai-autofix`
label whose review or comment came from a listed bot or from an `OWNER`, `MEMBER` or
`COLLABORATOR`. Compare it with the rule your inline workflow enforced, and edit the bot
list to match yours. List GitHub Apps by their `<app>[bot]` login, which belongs to one
App. Never list `github-actions[bot]`: every workflow's `GITHUB_TOKEN` acts as it, so it
names no particular workflow, and the reusable workflow refuses it (the `config` job's
`Refuse triggers from the shared workflow identity` step). Read [SECURITY-MODEL.md](SECURITY-MODEL.md) before you widen it.

### 6. Remove the inline copies

- **Who:** Operator
- **Operator STOP:** no

- Delete any inline fix-loop or scan workflow that the callers replace. Keep each caller
  in its own workflow file: two calls from one caller workflow share a concurrency group
  (see [REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md#concurrency)).
- Delete hard-coded paths and build commands from your own hooks and scripts; they are in
  `scan-config.yaml` now.
- Delete your inline workflow's own allowlist gate. Keep `scripts/check-fix-allowlist.py`,
  which setup installed in step 2. The reusable workflow runs that script from its own checkout (the `Safety gate` and
  `Re-enforce allowlist gate` steps).

### 7. Create the secrets

- **Who:** Operator (needs permission to manage repository secrets)
- **Operator STOP:** yes. A person creates the secrets; no script does.

The setup creates the `ai-autofix` and `needs-human-review` labels, and only checks that
`AUTOFIX_TOKEN` and either `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` exist.
Organisation secrets are not listed; check their repository access separately.
Create any that are missing (see
[FIX-LOOP.md](FIX-LOOP.md#secrets) for the token's permissions):

```bash
gh secret set AUTOFIX_TOKEN       # fine-grained token, this repository only, Contents read/write
gh secret set ANTHROPIC_API_KEY   # or CLAUDE_CODE_OAUTH_TOKEN
```

`AUTOFIX_TOKEN` is used only by the final push step (`apply-and-push` job,
`Push the vetted commit`).

### 8. Swap the required status checks

- **Who:** Operator (repository admin)
- **Operator STOP:** no

Open the pull request now, so that CI runs the scan callers. Once their jobs have run on
it, and before you merge, swap the requirements together. In one change, remove every job of an inline workflow you delete (or the
pull request waits for a check that never runs) and require the scan callers' jobs, as in
[TERRAFORM-MODULE-ADOPTION.md](TERRAFORM-MODULE-ADOPTION.md#7-require-the-scan-before-merging).
Requiring the new jobs only after the merge would leave this and any concurrent pull request
mergeable with no scan gate. The jobs to require:

- for the Terraform scan: Setup Scanning Tools, Trivy IaC Scan, Checkov Policy Scan,
  TFLint Scan and Aggregate Results, plus Snyk IaC Scan (Optional) if enabled;
- for the code scan: `Detect languages`, `Semgrep (csharp)` for enabled C#,
  `Semgrep (typescript)` for enabled TypeScript/JavaScript, and `Secret scan`.
  Keep `run-secret-scan: true` and `fail-on-findings: true`. Add every newly enabled
  language's matrix context to branch protection. One passing language check does
  not cover the other language or secrets. Enable callers on every pull request
  without path filters. See [consumer operations](consumer-repo-setup-guide.md#branch-protection).

Use the names on the pull request's Checks tab. Never require the fix loop's jobs: they
run only on a trusted review or a dispatch.

### 9. Review and merge

- **Who:** Operator, CI, then Reviewer
- **Operator STOP:** no

CI runs the scan callers on the pull request from step 8. The Reviewer checks the diff from step 2,
the pins from step 4 and the boundary from step 5, then approves. The Operator merges.

## Verify

- `STRICT=1 python /path/to/auto-code-scanning/scripts/validate-scan-config.py scan-config.yaml`
  prints `VALID`.
- A local commit runs the hooks through `hooks/dispatcher.sh`.
- For Terraform, the TFLint Scan job summary lists your cloud's ruleset (`azurerm`, `aws`
  or `google`), not another cloud's (the `Show TFLint version` step).
- Code scanning shows distinct categories: `<prefix>semgrep-csharp`,
  `<prefix>semgrep-typescript` and `<prefix>trivy-secrets`.
- On a test pull request labelled `ai-autofix`, a trusted review starts the fix loop. Its
  Analyze job runs with a read-only token, and only the push step uses `AUTOFIX_TOKEN`.
- A proposed fix that touches `.github/`, or a path containing a gated word such as
  `auth`, is not pushed. The pull request gets `needs-human-review` and a comment that
  names the reason (the `flag-human-review` job).

## Rollback

- **Who:** Operator (a repository admin), with Reviewer approval

1. Remove the new callers' jobs from the required status checks first. Otherwise the
   revert pull request waits for checks that never run.
2. Decide whether the restored inline fix loop may run. The revert also restores it, and
   if it reads the same `ai-autofix` label and secrets (`AUTOFIX_TOKEN` and the agent key,
   which step 7 had you create or check), it can push again as soon as the revert merges.
   If it may not, do one of these before the merge:
   - delete the token (`gh secret delete AUTOFIX_TOKEN`), then revoke the token itself;
   - leave the inline fix-loop file out of the revert.

   `gh workflow disable` finds only active workflows, so use it on the restored file
   after the merge, not before.
3. In a new pull request, revert the migration: `git revert <squash-commit>`, or
   `git revert -m 1 <merge-commit>` for a merge commit. The inline workflows and hooks
   come back from history. Get Reviewer approval and merge.
4. If the restored inline workflows had required status checks, add them back. The labels
   can stay.

## Version-specific migration notes

These notes are for repositories that installed an earlier release (v2 or early v3)
and are upgrading. Each one names what changed and what you must do. Re-vendor
`hooks/`, `scripts/` and `schemas/` together from the release you upgrade to, as in
[Getting started upgrades](SETUP-GUIDE.md#10-upgrade-between-releases).

Two terms recur below. The **trusted base** is the exact base commit of a pull
request: it has already been reviewed and merged, so CI reads policy (configuration,
suppressions, baselines, ignore files) from it rather than from the pull request's
own changes. An **occurrence fingerprint** is the `v1:` value in a scan report's
`fingerprint` field; it identifies exactly one finding, and any edit to the source
file changes it.

### Semgrep hook parse errors are warnings

The local `semgrep-csharp` and `semgrep-typescript` hooks used to block on every error in
Semgrep's report. `PartialParsing`, `Syntax error` and `Internal matching error` entries
that name a file are now warnings, so a commit can pass although such a file was only
partly scanned, or not at all. Findings and every other error still block.

To keep blocking on these errors, pass `--strict` to both hooks (`args: [--strict]` in
`.pre-commit-config.yaml`). The hook then reports only a tool error, and
`SCAN_ALLOW_TOOL_ERRORS=1` turns the block off. See
[Semgrep warnings](HOOK-REFERENCE.md#semgrep-warnings).

### Caller SARIF permissions

All existing callers with explicit permission blocks must grant `actions: read` alongside `contents: read`,
`security-events: write` and `pull-requests: write` when calling either
`reusable-scan.yml` (IaC) or `code-security-scan.yml` (app code).
Their SARIF upload jobs request this permission unconditionally, so public callers
also need it to pass permission-ceiling validation, even with `upload-sarif: false`.
Private callers additionally need it because the SARIF upload reads the workflow
run; without `actions: read` that API call fails with `Resource not accessible by
integration`. Update the caller's permission ceiling before upgrading, including
any intermediate reusable workflow. The templates in `templates/workflows/`
include this permission.

### Trusted base inline skip migration

Re-vendor `scripts/scan.py` and `scripts/scan_policy.py` together and upgrade the
reusable scan to a release containing the trusted-base inline skip fix. Existing
Terraform `#checkov:skip=<ID>:<reason>` comments are honoured when the same ID and
justification remain on the same resource in the same file as at the trusted
base commit. They do not need schema-2.0 registry entries. Line shifts or unrelated
resource edits do not invalidate these reviewed skips.

Module-block skips also match plain, `for_each` and `count` calls and require the
same literal source in base. An unchanged literal remote source can approve the
module block itself; traversal into remote modules still fails closed. Nested resource
skips use the scanner's immediate caller file and full module address, including
when the root module is below the scanned directory. Every local call name and
source in that chain must still match the trusted base; new, renamed, repointed
or ambiguous chains retain their findings.
If multiple current roots share the same reported address, declaration and
immediate caller, their skips remain findings even if only one chain is trusted.

Files containing syntax the inline matcher cannot fully model fail closed: if
either the trusted base or current version contains a heredoc inside a quoted
template's interpolation, no inline skip from that file is honoured. Heredocs
containing template openers (`${` or `%{`, even escaped openers) are also rejected
conservatively, covering heredocs nested inside another heredoc's interpolation.
All skipped checks in these files remain unapproved findings and need schema-2.0
registry approvals in base policy, even when their comments are unchanged.
Unchanged skips in ordinary files continue to be honoured.

A PR adding or changing a skip, its reason, check ID, resource or file still
reports a finding and needs a schema-2.0 occurrence approval in base policy.
Deleting a skip restores the active check; an old base skip cannot hide a failure.
Keep `allow-inline-checkov-skips` at its default `false` to enforce this boundary.

For identical local and CI decisions, pass `python scripts/scan.py <directory>
--policy-root <separate-base-checkout>` using the exact PR base commit. With no
explicit policy checkout, the local inline matcher reads the current
`origin/HEAD` (or `origin/main`) commit from Git objects. Fetch that remote branch
first; an older fork point cannot restore a skip removed on the current base.
If no base is available, skips remain active. See
[suppression governance](SUPPRESSION-GOVERNANCE.md#scan-policy-and-occurrence-approval-migration)
for the complete rule and the separate registry migration.

### Push-object and staged-config validation migration

Re-vendor `hooks/`, `scripts/validate-scan-config.py` and `schemas/` together.
Pre-push scanners now scan a private copy of **each local object named by Git's
stdin transaction**, including new branches, annotated tags, alternate destinations
and non-HEAD/multiple refs. Each ref selects files changed between its remote
object and pushed object; deleted refs and deleted files scan nothing. New branches
compare against the merge base with the destination remote's tracked default branch
(`refs/remotes/<remote>/HEAD`). Without a usable default/merge base, paths come from
commits absent from direct tracking refs unambiguously owned by the destination's
fetch mappings. Negative refspecs are honoured. Symbolic refs, overlapping ownership
and fetch targets outside `refs/remotes/` cannot prove destination ancestry. Unknown
destinations or unsafe/ambiguous mappings conservatively scan all reachable ancestry;
other remotes never exclude commits. Keep destination tracking refs current before pushing.
Uncommitted files, checkout filters and archive attributes cannot replace the
scanned bytes. Terraform scans exclude unchanged source files even in selected
directories, so pre-existing findings elsewhere do not block a clean change.
Required tracked policy files still come from the pushed tip, even when unchanged.
Both `.tf` and `.tf.json` changes trigger IaC scanners. TFLint retains the complete
pushed tree as analysis context and filters reported findings to changed files,
so unchanged variable consumers are available without gating unrelated findings.
A changed `.cs`/`.csproj` file triggers a build of the complete pushed solution.
The temporary copy is deleted after scanning; source files and the index are
untouched. Reports are exported to the consumer's `.scanning/last-scan.json` before
cleanup, and earlier reports are cleared when the next attempt produces no report.
Checkov, Trivy IaC and Snyk IaC use file-only snapshots: unchanged, unrelated
symlinks and submodules are excluded and do not block those scanners. Changed
links and submodules still block. TFLint and dotnet build require the complete
pushed tree for context; any link or submodule anywhere in that tree blocks them.
Unavailable/non-tree objects, selected symlinks, submodules and filesystem path collisions
block the push because a complete isolated scan cannot be guaranteed.
Transaction-bound validation is fail-closed: setup errors, malformed transactions
or configuration, unsafe tree entries and missing required policies return `1`.
Configuration shape errors name the invalid key on one line; they never fall
back to defaults. This includes errors in the adapter's runner configuration.

**Track scanner policy before upgrading.** Push scans require the policy scanner's
`.checkov.yaml` in the pushed tree under
`.scanning/configs`, or under a tracked repository-relative `SCAN_CONFIG_DIR`.
Older guides ignored `.scanning/` entirely. The canonical guide now retains
`.scanning/configs/`; for an existing installation either force-add the required policy files
or commit them under another directory and configure `SCAN_CONFIG_DIR` accordingly.
An absolute override must resolve inside the consumer repository. Missing required
policies or an external policy directory blocks the push; the runner never silently
falls back to different rules. Config files and source bytes come from the same tip.
The linter instead requires an external trusted `SCAN_TFLINT_CONFIG` and
`SCAN_TFLINT_PLUGIN_DIR`, as described in the
[trusted-input migration](#trusted-execution-and-output-migration).
Individual legacy wrappers remain available only through the opt-in below.

- **Lefthook:** replace the `pre-push` block with the current
  `templates/lefthook/lefthook.yml` block. It has one command with `use_stdin: true`
  and no file glob, which fans out the complete transaction to all selected tools.
  Its `--remote '{1}'` passes Git's destination remote to new-branch selection,
  including destination paths containing spaces.
  Adjust its `--hooks` list to the push scanners you enable.
- **pre-commit:** after installing its push hook, run
  `python hooks/pre-push.py --install-pre-commit` from the consumer root. The
  current setup-scan-fix scripts do this automatically. The adapter preserves the
  original hook, runs every configured platform push scanner against all refs,
  then forwards the complete input to the original runner for other hooks. Python
  and PyYAML are required. Reinstall the adapter if you replace the push hook.
  Older setup-scanning installers need this manual step after vendoring `hooks/`.
  The runner's ref environment variables alone do not preserve a multi-ref push.
  The adapter recognizes platform repository entries and local entries that
  explicitly call the vendored dispatcher. It removes only those handled entries
  from a temporary config for the saved runner; unrelated IDs/aliases and user
  skip settings stay intact. Explicit per-hook stage overrides (including legacy
  `push`) take precedence; otherwise platform manifest
  stages apply before configuration-wide defaults. Windows runners prefer PowerShell
  7, then Windows PowerShell, then Git Bash, as the dispatcher does.

For manual validation, feed a real four-field transaction to a push wrapper or
`python hooks/pre-push.py --remote origin --hooks checkov,tflint,dotnet-build` on stdin.
Direct Bash/PowerShell wrappers also accept `--remote origin`. Without a remote
option, directly installed Git hooks consume Git's positional remote name and URL.
For manual invocations without either form of remote argument,
the runner cannot establish destination ownership and conservatively scans
reachable ancestry for new refs. A direct
`pre-commit run --hook-stage pre-push --all-files` has no transaction and blocks.
During a reviewed migration only, `SCAN_LEGACY_PUSH_STATE=1` explicitly restores
the old index/tracking-ref/worktree behavior for individual push wrappers. It is
off by default and provides no assurance about the pushed objects. The adapter
and batch runner always use snapshots.

The local hook off-switch cannot suppress push-object scans through an unstaged
config edit: push scans read an explicit `local_hooks_enabled: false` from the
pushed tree itself. Config validation rejects staged symlinks/type changes to
unsupported objects and always checks the exact
root `scan-config.yaml` blob in the consumer's index, even when hook code is in
a separate package or the worktree file differs. Python, PyYAML, the vendored
schema and jsonschema are required; missing validation infrastructure blocks by
default. A configured build path must remain inside the snapshot, and a missing
build solution blocks. `SCAN_ALLOW_TOOL_ERRORS=1` explicitly retains the former local validation
fail-open behavior for missing prerequisites. Invalid staged YAML still blocks.
CI remains the authoritative backstop.

### Scan policy and occurrence approval migration

Pull-request scans use policy from the exact base commit. Language selection,
scanner configuration and ignore files, the configured suppression registry, and
`.scan-baseline/baseline.json` become effective after their policy change reaches
the protected base. Push scans use the pushed commit. Scanner helpers default to
the published platform repository. Set `scanning-repository` explicitly only for
a reviewed mirror, and align `scanning-repo-ref` with the workflow revision. Pin reusable workflows and
`scanning-repo-ref` to the same reviewed release or commit, and protect caller
workflows and their inputs through repository review rules.

**Adopter action required:** migrate suppression registries and baselines to
schema `2.0`. Each entry requires a `fingerprint` copied from a current scan report.
The `v1:` fingerprint binds the scanner, rule, repository-relative path, resource,
line range and SHA-256 of the source file (CRLF normalized to LF). A source edit
invalidates approval. Each entry applies to one occurrence; additional copies
remain active. A missing source file or location cannot match an exact exception.
`file_pattern`, when supplied, further restricts the match.

Generate current fingerprints with
`python scripts/scan.py --skip-baseline --skip-suppressions --format json`, review
the occurrences and their justification, and copy the approved fingerprints into
the registry. That command lists only CRITICAL and HIGH findings of Checkov and the Trivy
IaC scan; see [which findings it covers](SUPPRESSION-GOVERNANCE.md#scan-policy-and-occurrence-approval-migration).
Regenerate baselines with `scripts/create-baseline.ps1 -Force`, and read its warnings: a
skipped scanner leaves the new baseline without its entries;
baseline creation now uses the same identity as local scans and CI. Invocations
from a subdirectory scan relative to that directory, while the default output
goes to the repository's `.scan-baseline` so the policy loader can find it.
Explicit output paths retain their invocation-relative meaning. The baseline
keeps a separate entry for each occurrence. Existing broad keys cannot be
automatically converted into an occurrence approval.

Baseline creation uses the hooks' passive Checkov policy from
`.scanning/configs/.checkov.yaml` (or `SCAN_CONFIG_DIR`) and always supplies an
explicit generated configuration. Executable policy options are rejected;
automatic discovery cannot load another configuration. Install Checkov, Trivy
and TFLint outside both the scanned directories and the consumer checkout:
baseline creation rejects repository executables, including linked paths.
Its Python interpreter is verified before any capability probe and reused by
both policy generation and baseline finalization.
The invoked path and resolved target are both checked, including virtual
environment startup locations. Virtual environments must also stay outside
the scanned and consumer checkouts.

During a reviewed migration only, the reusable IaC workflow's
`allow-legacy-exceptions: true`, the local scanner's `--allow-legacy-exceptions`,
or the hook environment `SCAN_ALLOW_LEGACY_EXCEPTIONS=1` explicitly enables schema
`1.0` matching. These are off by default. Approval, date and expiry validation
still apply. HIGH and CRITICAL always require `approved_by`; registry settings
can add approval levels but cannot remove that floor. Severity is required. A finding
reported as HIGH or CRITICAL needs `approved_by` even when its entry declares a lower
severity; added levels are checked against the declared severity only. Expiry is capped at
180 days.

Source inline skips require the trusted-base comparison described above:
unchanged base-approved skips are honoured in supported files; all others
remain in the gate and report. App-code scans disable inline suppression comments. To
retain source inline policy for the policy scanner during migration, trusted
IaC callers can explicitly set `allow-inline-checkov-skips: true` (default
`false`). Explicit caller skip lists and the platform's reviewed cloud
configuration remain supported. Checkov findings without severity are treated as
HIGH so missing metadata cannot weaken the gate.

Enabled scanner job failures, missing or invalid reports, parser errors and
report-write failures block completion independently of findings.
`fail-on-findings: false` only relaxes the findings threshold; it never permits
incomplete scans. Local compatibility settings do not relax the CI aggregate.

Hooks validate `suppressions.file` from `scan-config.yaml`, defaulting to the
repository-root `.scan-suppressions.yaml`, exactly as CI does. Downloaded setup
copies are templates rather than an active registry. Re-vendor both `hooks/` and
`scripts/` together; the hook and standalone validators share one implementation.
Python and PyYAML are required for registry validation.

### Trusted execution and output migration

Re-vendor hooks and scripts together. Output paths now reject symbolic links and
Windows reparse points, including links in parent directories. Replace linked
report/configuration destinations with real directories before running setup or
scans. This also applies to explicit output paths and workflow output files. PowerShell
resolves destinations from the session location, including after `Set-Location`.

ESLint and Prettier default to externally provisioned tooling. Set
`SCAN_ESLINT_BIN` / `SCAN_ESLINT_CONFIG` and
`SCAN_PRETTIER_BIN` / `SCAN_PRETTIER_CONFIG` to absolute, trusted files outside the
scanned checkout. Use ESLint 9 or newer: its config lookup is disabled and the
explicit external config determines parsers and plugins. Prettier also receives
only the explicit external config and runs from its directory with absolute input
paths. Plugin-name resolution and the default ignore file are therefore relative
to that trusted directory. Install the tools and their plugins outside
the scanned repository; review the configuration as executable code. Missing
trusted inputs block the hook. Extra hook arguments are rejected in this mode.
For developer-owned repositories only, `SCAN_TRUST_REPO_CODE=1` explicitly restores
repository-local binaries, package resolution and executable configuration. Do not
set this option when reviewing an untrusted checkout.

TFLint requires `SCAN_TFLINT_CONFIG` to name an absolute, reviewed configuration
outside the checkout (with a `.hcl` extension), and `SCAN_TFLINT_PLUGIN_DIR` to
name an external plugin cache. Remove all `plugin_dir` settings from the config
so they cannot override that cache. Review plugin sources and exact versions.
Both initialization and scanning use that exact config; a missing config or failed
initialization blocks the hook, and extra hook arguments cannot override it.
The pre-commit templates use the platform's TFLint hook instead of a separate
wrapper. Copy the selected cloud config to the trusted location as an operator
provisioning step. Keep that location and its cache outside contributor control.

Setup requires Python 3.11 or newer and Git from your managed package source.
Windows Bash hook path checks also require Python; native POSIX link checks
remain available without a JSON parser. Setup validates its destination paths
and trees, so unrelated source/dependency symlinks can remain in the checkout.
It no longer bootstraps a package manager from downloaded script text.
Scanner binaries are selected from `scripts/scanner-downloads.json`, verified
against its committed SHA-256 values before archive parsing, and installed under
`~/.local-scanning-tools/bin`. Add that directory to PATH for later sessions.
Direct Python and optional package installs use exact versions. YAML validation
uses the default safe loader; custom YAML tags may now need a dedicated validator.

Executable template references and the default helper checkout use release-managed
tags. Adopters should replace each tag with the full commit SHA that the release
tag points to, and set `scanning-repo-ref` / `scanning_repo_ref` to that same SHA.
See [VERSION-PINNING.md](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to).
Review and bump those release commit pins and re-vendor together when upgrading.
Report comments allow links only to expected HTTPS documentation hosts and omit
complete rows if the encoded table reaches its size budget. Configuration readers
exclude checkout imports while retaining trusted user-level packages installed by
no-admin setup.

## References

- [REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md): inputs, secrets and permissions.
- [FIX-LOOP.md](FIX-LOOP.md) and [SECURITY-MODEL.md](SECURITY-MODEL.md): how the fix loop
  works and what it trusts.
- [VERSION-PINNING.md](VERSION-PINNING.md): pinning rules.
- [BUMP-THE-SCAN.md](BUMP-THE-SCAN.md): later upgrades.
- [Getting started](SETUP-GUIDE.md): first-time setup.
- [Consumer operations](consumer-repo-setup-guide.md): branch protection and maintenance.
