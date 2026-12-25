# Runbook: Bump the Scan

Move a repository's Terraform scan caller to a new release of this platform, and record
what changes in its results. For installed local hooks, also follow
[Getting started upgrades](SETUP-GUIDE.md#10-upgrade-between-releases): re-vendor
shared files and move every local and hosted pin together.

The current release is `v3.1.7`. <!-- x-release-please-version -->

References below name searchable jobs, steps and keys in the linked files. When
upgrading, inspect those names at the release commit you are evaluating. Workflow
files are under `.github/workflows/`; other paths are relative to the repository root.

## Purpose

A release can change scanner versions, configs and rules, so the same Terraform can
produce different results. This runbook moves the two pins together, records the failed
checks before and after, and makes someone decide what to do about each new one before
the change merges.

## When to use

- A new release of this platform is published and you want it.
- Your caller still pins a release before `v2.1.0`. Read
  [Upgrading from a release before 2.1.0](VERSION-PINNING.md#upgrading-from-a-release-before-210)
  first.
- Dependabot opened a pull request that changes the `uses:` line of your scan caller.
  Dependabot updates `uses:` references to reusable workflows
  ([GitHub Docs: Keeping your actions up to date with Dependabot][gh-dependabot]). Nothing
  in those docs covers workflow inputs, so move `scanning-repo-ref` yourself (step 4).

## Prerequisites

- A caller workflow for `reusable-scan.yml`, such as the one in
  [TERRAFORM-MODULE-ADOPTION.md](TERRAFORM-MODULE-ADOPTION.md). This runbook calls it
  `terraform-scan.yml`.
- The caller runs on `pull_request`, `push` to the default branch and
  `workflow_dispatch`, like the `on` block in the
  [terraform-scan.yml caller template](../templates/workflows/terraform-scan.yml).
- The reviewed platform repository holds the target release. The default is
  `agenticcodingops/auto-code-scanning`; a mirror requires an explicit
  `scanning-repository`. See [configuration sources](REUSABLE-WORKFLOWS.md#configs-come-from-the-reviewed-platform-revision).
- `gh` (GitHub CLI), authenticated as someone who can run the repository's workflows and
  download their artifacts, and `jq`.
- A second maintainer to review the pull request.

Roles: the **Operator** is the maintainer doing the bump. The **Reviewer** approves the
pull request. **CI** is GitHub Actions.

## Steps

### 1. Read what changed

- **Who:** Operator
- **Operator STOP:** no

In a clone of this platform, list what the scan installs and reads between your current
pin and the target release, and note every changed scanner version, config and rule:

```bash
git fetch --tags origin
git diff <current-pin> vX.Y.Z -- .github/workflows/reusable-scan.yml configs/ scripts/
```

`scripts/` matters because the scan runs helpers from it at `scanning-repo-ref`: they apply
the policy and decide whether the scan passes (the `setup` job's
`Copy configs to .scanning/configs` step).

`CHANGELOG.md` is not enough: release-please leaves out `ci:`, `chore:` and `build:`
commits (the `changelog-sections` entries with `hidden: true` in
[release-please-config.json](../release-please-config.json)), and scanner pins have
been changed under `ci(scan):`.

For a target of `v2.2.0` or later, the tag's Release Verification run
(`release-verify.yml`) logs the Checkov, Trivy and TFLint versions and the azurerm
ruleset. The aws and google ruleset versions are the `plugin` blocks in
`configs/<cloud>/.tflint.hcl` at the target commit (step 2). The scanner versions of the
current release are also in
[VERSION-PINNING.md](VERSION-PINNING.md#scanner-versions-in-the-terraform-scan).

### 2. Find the commit of the target release

- **Who:** Operator
- **Operator STOP:** no

Pin the commit the release tag points to, as described in
[VERSION-PINNING.md](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to):

```bash
git ls-remote https://github.com/agenticcodingops/auto-code-scanning 'refs/tags/vX.Y.Z*'
```

An annotated tag lists two lines; use the commit on the line ending in `^{}`. Check the
same commit exists in the reviewed platform or explicitly selected mirror.

### 3. Record the failed checks before the bump

- **Who:** Operator
- **Operator STOP:** no

Run the scan on the default branch at the current pin, then save its findings. The
`aggregated-results` artifact is kept for one day only (`retention-days` on the
`aggregate` job's `Upload aggregated results` step in
[reusable-scan.yml](../.github/workflows/reusable-scan.yml)), so download it soon
after the run.

```bash
BRANCH="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)"
git fetch origin "$BRANCH"
gh workflow run terraform-scan.yml --ref "$BRANCH"
# List the dispatched runs for the branch's current commit; use the one created just now.
gh run list --workflow terraform-scan.yml --event workflow_dispatch \
  --commit "$(git rev-parse "origin/$BRANCH")" --limit 5 --json databaseId,createdAt,status
gh run watch <run-id>
gh run download <run-id> --name aggregated-results --dir before
# LC_ALL=C sorts by byte, so step 6 can compare this file from any shell.
jq -r '.findings[] | select((.suppressed or .baseline) | not)
       | [.severity, .tool, .rule_id, .file, (.resource // ""), (.line // 0), (.end_line // .line // 0), (.fingerprint // "")] | @tsv' before/aggregated.json \
  | LC_ALL=C sort > before.tsv
```

`aggregated.json` lists every finding with `suppressed` and `baseline` flags
(the `findings` list and `apply_exceptions()` call in
[aggregate_scan.py](../scripts/aggregate_scan.py), invoked by the `aggregate` job's
`Aggregate and filter results` step in
[reusable-scan.yml](../.github/workflows/reusable-scan.yml)); the filter keeps the active ones.
Save the run's job summaries too: the `scan-trivy` job's `Show Trivy version` step and
the `scan-tflint` job's `Show TFLint version` step in that workflow name the Trivy,
TFLint and ruleset versions.

The current aggregate includes secret findings as well as IaC findings. Compare
those entries and, when uploads are enabled, the `trivy-secrets` code scanning
category. Scanner health is a separate mandatory gate.

### 4. Move both pins in one commit

- **Who:** Operator
- **Operator STOP:** no

On a new branch, change the `uses:` commit and `scanning-repo-ref` together, in the same
commit:

```yaml
jobs:
  terraform-scan:
    uses: OWNER/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # vX.Y.Z
    with:
      # Keep your other inputs, including the required cloud-provider.
      scanning-repo-ref: <commit-sha>
```

The `uses:` ref selects the workflow. `scanning-repo-ref` selects the configs it scans
with (the `setup` job's `Checkout scanning repo configs` step in
[reusable-scan.yml](../.github/workflows/reusable-scan.yml)). If they differ, the run uses
one release's workflow with another release's configs. The default is
`on.workflow_call.inputs.scanning-repo-ref.default` in the workflow revision that
`uses:` pins. Starting with **v2.3.4**, release-please sets it to that release's tag
(the **2.3.4** entry in [CHANGELOG.md](../CHANGELOG.md)), so an unset input reads
the same release's configs. Earlier releases default to `v1.0.0`, which is not a
tag, so a caller pinned to one of them must set it.

Find every other pin to this platform and move it in the same pull request:

```bash
grep -rnE 'auto-code-scanning|scanning-repo-ref|scanning_repo(_ref)?:' .github/workflows
grep -n -A1 'auto-code-scanning' .pre-commit-config.yaml 2>/dev/null   # the rev: line follows
```

That includes the caller's `with.scanning_repo_ref`, declared as
`on.workflow_call.inputs.scanning_repo_ref` in
[autonomous-fix.yml](../.github/workflows/autonomous-fix.yml), and a pre-commit `rev:`.

If an `autonomous-fix.yml` caller is among the pins, compare
`.github/workflows/autonomous-fix.yml`, `scripts/check-fix-allowlist.py` and
`templates/fix-loop/autonomous-fix.yml` between the old and the new commit. For example,
run `git diff <old-sha> <new-sha> -- <those paths>` in a clone of the reviewed platform, or
use GitHub's compare view. If any of them changed, check each job's `permissions:`
against the grants on your caller's job, because a called workflow cannot raise them. Have
the Reviewer read that diff in step 8. After the merge, repeat the fix-loop checks in
[CONSUMER-MIGRATION.md](CONSUMER-MIGRATION.md#verify). If you would rather not review the
fix loop in a scan bump, move its pins in a separate pull request and do these checks
there.

### 5. Open the pull request

- **Who:** Operator, then CI
- **Operator STOP:** no

Push the branch and open a pull request. CI runs the scan with the new pins.

### 6. Record the failed checks after the bump

- **Who:** Operator
- **Operator STOP:** no

Take the scan run of the pull request, and compare it with the run from step 3:

```bash
# The pull request run for the commit you pushed in step 5.
gh run list --workflow terraform-scan.yml --event pull_request \
  --commit "$(git rev-parse HEAD)" --limit 5 --json databaseId,createdAt,status
gh run watch <run-id>   # the artifact is uploaded even when the gate fails
gh run download <run-id> --name aggregated-results --dir after
# Compare only two complete scans. See below for a release before v3.0.0.
if jq -e '.scan_complete == true' before/aggregated.json && jq -e '.scan_complete == true' after/aggregated.json; then
  jq -r '.findings[] | select((.suppressed or .baseline) | not)
         | [.severity, .tool, .rule_id, .file, (.resource // ""), (.line // 0), (.end_line // .line // 0), (.fingerprint // "")] | @tsv' after/aggregated.json \
    | LC_ALL=C sort > after.tsv
  LC_ALL=C comm -13 before.tsv after.tsv > new.tsv     # failing only after the bump
  LC_ALL=C comm -23 before.tsv after.tsv > gone.tsv    # failing only before the bump
else
  echo "Not compared: a scan is incomplete" >&2
fi
```

If a report prints `false`, the block compares nothing: a scanner failed or its report was rejected,
so its findings are missing and would look resolved in `gone.tsv`. `health_errors` in that
file names the cause. Fix it and take a new run. Reports from releases before **v3.0.0**
have no `scan_complete` field and always print `false`: check every scanner's job and
report as under [Verify](#verify), then run the comparison commands without the `if`.

The TSV identity includes resource, line range and occurrence fingerprint;
duplicate records are retained rather than collapsed by `sort -u`. Across aggregate
format changes, these are candidate differences rather than proof of new/resolved
findings: older releases can omit end lines and fingerprints. Reconcile using the
fields present in both reports, review ambiguous matches manually, and retain the
new report's full occurrence detail. Do not approve or dismiss a finding solely
because a format change altered its comparison identity.
`comm` needs both files sorted in the collation it runs under, so keep `LC_ALL=C` on every
`sort` and `comm`. If you made `before.tsv` without it, re-sort it first with
`LC_ALL=C sort -o before.tsv before.tsv`. If `comm` prints "not in sorted order", do
not use its output. Download the artifact within a day of the run: it is kept for one day.

Paste `new.tsv` and `gone.tsv` into the pull request description, with the scanner
versions from both runs' job summaries. Compare the `trivy-secrets` alerts too.

### 7. Decide how each newly failing check is handled

- **Who:** Operator and Reviewer
- **Operator STOP:** yes. Do not merge until every line of `new.tsv` has a recorded
  decision and every line of `gone.tsv` has a recorded reason.

For **v3.0.0 and later**, active CRITICAL and HIGH findings fail when
`fail-on-findings: true`, its default. Checkov findings without severity count as
HIGH; TFLint errors count as HIGH. Missing tools, failed jobs and incomplete
reports fail even in report-only mode. See
[the workflow gate](REUSABLE-WORKFLOWS.md#the-gate-counts-critical-and-high-only).
For older targets, prefer upgrading to **v3.0.0 or later**. If an older target
must be retained, inspect its severity mapping and require both independent
report validation and a finding gate that includes HIGH/CRITICAL Trivy secret
findings, as described under [Verify](#verify). Report-health checks alone do not
gate findings.

| Decision | Required action |
|---|---|
| Fix | Correct the source and confirm the finding disappears in a complete scan. |
| Baseline existing debt | Review the exact occurrence fingerprint emitted by the current scan and create a schema-2.0 baseline entry. |
| Approve an exception | Add a schema-2.0 suppression with its exact fingerprint, justification, owner, approval and bounded expiry. |

Neither baselines nor suppressions approve a whole rule or all files. Each entry
binds the tool, rule, repository path, resource, line range and source-content hash;
source changes invalidate approval. Do not generate the old `rule_id|file` hash.
Follow [Getting started baselines](SETUP-GUIDE.md#9-suppressions-and-baselines) and
[suppression governance](SUPPRESSION-GOVERNANCE.md#approval-lifecycle) for creation,
validation and approval. HIGH/CRITICAL exceptions need security approval and expiry
is capped at 180 days.

Pull-request scans read policy from the exact base commit. An exception added in
this pull request becomes effective only after it enters that protected base.
When needed, merge a separate reviewed policy change, then update this branch from the base
so that a new pull request run starts. Re-running the old run is not enough: it keeps the
old base commit. Do not
weaken scanner health or finding gates to make the upgrade pass.

### 8. Review and merge

- **Who:** Reviewer, then Operator
- **Operator STOP:** no

The Reviewer checks that every workflow/helper/local pin names the same commit, that every new failing check
has a decision and that every line of `gone.tsv` has a reason. The Operator merges. CI
runs the scan on the default branch.

## Verify

- The pull request run used the new versions: its Trivy and TFLint job summaries, and
  the Checkov banner in its log, match the scanner versions pinned at the target release.
  Those versions are listed in
  [VERSION-PINNING.md](VERSION-PINNING.md#scanner-versions-in-the-terraform-scan) at that
  release, and recorded by the target tag's Release Verification run (the Trivy and
  TFLint job summaries, and the Checkov banner in its log). That run covers the azurerm
  ruleset only: for your cloud's TFLint ruleset, read `configs/<cloud>/.tflint.hcl` at the
  target commit. For `v2.1.0`, its `CHANGELOG.md` entry lists them. Later entries are
  generated from commit subjects, so they name a scanner version only when a commit
  subject does.
- The Setup Scanning Tools, Trivy IaC Scan, Checkov Policy Scan, TFLint Scan and Aggregate
  Results jobs all passed. The `aggregate` job in
  [reusable-scan.yml](../.github/workflows/reusable-scan.yml) uses `if: always()`, so it
  runs even when a scan job fails; check every job.
- The `checkov-results` artifact contains `checkov-results.json`. Before `v2.1.0`, Checkov
  wrote no report (the 2.1.0 entry of `CHANGELOG.md`).
- The Trivy and TFLint reports are usable. For **v3.0.0 and later**, findings are
  gated by aggregation, and scanner failures or incomplete reports fail the scan
  (the `SCANNER_RESULTS` and `health_errors` checks in
  [aggregate_scan.py](../scripts/aggregate_scan.py)). Earlier releases, including
  **v2.2.0**, can pass despite scanner failures or missing reports, and can omit
  secret findings from the finding gate. Upgrade those targets, or require both
  independent report validation and a gate that evaluates HIGH/CRITICAL Trivy
  secret findings.
  The `scan-trivy` job's `Upload Trivy results` step and the `scan-tflint` job's
  `Upload TFLint results` step in
  [reusable-scan.yml](../.github/workflows/reusable-scan.yml) set `retention-days: 1`.
  Use the pull request run from step 6:

  ```bash
  gh run download <run-id> --name trivy-results --dir after-trivy
  jq -e 'has("SchemaVersion")' after-trivy/trivy-iac-results.json >/dev/null
  jq -e 'has("SchemaVersion")' after-trivy/trivy-secrets-results.json >/dev/null   # check it, never print it
  gh run download <run-id> --name tflint-results --dir after-tflint
  jq -e '(.errors | length) == 0' after-tflint/tflint-results.json >/dev/null
  ```

  These quick sanity checks mirror checks in the `verify` job's `Check the reports`
  step in [reusable-scan-self-test.yml](../.github/workflows/reusable-scan-self-test.yml);
  neither these commands nor that self-test are a complete report validator or
  finding gate. For **v3.0.0 and later**, scanner health is already enforced by
  the reusable scan's aggregate job; a separate report-verification job is optional.
  If retaining an older release, require an independent report-validation job
  that checks structure and scanner errors: reject missing or malformed reports,
  Checkov parsing errors, missing/non-array TFLint `issues`, and TFLint errors.
  Use `load_report()` and `validate_report()` in
  [scan_reports.py](../scripts/scan_reports.py) as the validation reference,
  adapted to the pinned scanners' report formats. Separately require a finding
  gate that includes HIGH/CRITICAL Trivy secret findings; report health alone
  cannot reject a valid report containing a secret. See
  [REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md#scanner-health-and-secret-findings)
  for the current enforcement behavior.
- If every finding of one tool moved to `gone.tsv`, treat that scanner as broken until its
  log and report show it ran and Aggregate read its findings.
- The first run on the default branch after the merge passed.

## Rollback

- **Who:** Operator, with Reviewer approval

1. On a new branch, move every pin you changed in step 4 back to the previous commit:
   `uses:`, `scanning-repo-ref`, any `autonomous-fix.yml` caller's `uses:` and
   `scanning_repo_ref`, and a pre-commit `rev:`. Either `git revert` the original pin
   commits (still in your clone, or fetch them with `git fetch origin pull/<N>/head`) or
   edit the pins by hand. Revert the squash commit, or use the pull request's Revert
   button, only if the bump pull request changed nothing but pins: both also undo the
   Terraform fixes and baseline entries made in step 7.
2. Restore vendored hooks, schemas and shared scripts from the same previous revision.
   Restore the pre-upgrade runner file and `.scanning/configs/`, including reviewed
   consumer-specific settings.
   Remove any baseline or suppression entries you added only for the new release.
3. Check that the pull request run used the previous release's versions (job summaries
   and the Checkov banner). Its failed checks need not match `before.tsv`: Terraform
   merged since the bump, including the step 7 fixes, changes them. Record any
   difference.
4. The Reviewer approves; the Operator merges.

## References

- [VERSION-PINNING.md](VERSION-PINNING.md): pinning rules and scanner versions.
- [Repository pin inventory](VERSION-PINNING.md#repository-pin-inventory): maintainer
  snapshot of repeated pins, update lanes, existing preconditions and drift.
- [REUSABLE-WORKFLOWS.md](REUSABLE-WORKFLOWS.md): inputs, outputs and behaviour of
  `reusable-scan.yml`.
- [SUPPRESSION-GOVERNANCE.md](SUPPRESSION-GOVERNANCE.md): approval and expiry of
  suppressions.
- `CHANGELOG.md`: what each release changed.
- [GitHub Docs: Keeping your actions up to date with Dependabot][gh-dependabot]

[gh-dependabot]: https://docs.github.com/en/code-security/dependabot/working-with-dependabot/keeping-your-actions-up-to-date-with-dependabot
