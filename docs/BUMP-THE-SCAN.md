# Compare results after an upgrade

A new release can change the versions, settings and rules of the scanners, so the same Terraform can give other results. This guide
moves your Terraform scan to a new release and records which findings appear and which disappear, so that your team can show why it
accepted each one. For a normal upgrade, or for a repository with local hooks, use
[Upgrade to a newer release](UPGRADING.md).

The current release is `v3.1.7`. <!-- x-release-please-version -->

Before you start, you need:

- a workflow file that calls `reusable-scan.yml`, such as the one in
  [Scan a Terraform module](TERRAFORM-MODULE-ADOPTION.md). This guide calls it `terraform-scan.yml`. It must run on `pull_request`, on `push` to
  the default branch and on `workflow_dispatch`, like [the shipped file](../templates/workflows/terraform-scan.yml);
- the [GitHub CLI](https://cli.github.com/) (`gh`) and `jq`, and Bash with `sort` and `comm`;
- a clone of the platform, and a second person who can review the pull request.

If your file names a release before `v2.1.0`, first read
[the warning about those releases](VERSION-PINNING.md#upgrading-from-a-release-before-210).

If Dependabot opened the pull request, it changed only the `uses:` line. Move `scanning-repo-ref` yourself, in step 4.

## 1. Read what changed

In your clone of the platform, show the difference between the commit that you use now and the new release. Write down each changed scanner
version, setting and rule:

```bash
git fetch --tags origin
git diff <current-pin> vX.Y.Z -- .github/workflows/reusable-scan.yml configs/ scripts/
```

`scripts/` is in the list because the scan runs helpers from it. They apply the exceptions and decide whether the scan passes.

Do not rely on `CHANGELOG.md` alone. It leaves out commits of the types `ci:`, `chore:` and `build:`, and some scanner versions were
changed under `ci(scan):`.

From `v2.2.0`, the workflow run **Release Verification** on the tag of each release shows the versions of Checkov, Trivy and TFLint, and of
the TFLint rules for Azure. For the rules of AWS and Google Cloud, read the `plugin` blocks in `configs/<cloud>/.tflint.hcl` of the
new release. The versions of the current release are also in
[Choose and pin a version](VERSION-PINNING.md#scanner-versions-in-the-terraform-scan).

## 2. Find the commit of the new release

```bash
git ls-remote https://github.com/agenticcodingops/auto-code-scanning 'refs/tags/vX.Y.Z*'
```

If you see two lines, use the commit on the line that ends in `^{}`. If you use a mirror, check that it has the same commit, and keep
`scanning-repository` set to the mirror in your workflow file.

## 3. Record the findings before the change

Run the scan on the default branch with the old version, and save its findings. GitHub keeps the `aggregated-results` file
for one day only, so download it soon after the run.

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

`aggregated.json` has every finding, with the marks `suppressed` and `baseline`. The filter keeps the findings that are still open, secrets
included.

Also save the summaries of the run. The steps `Show Trivy version` and `Show TFLint version` show the versions of Trivy, TFLint and its rules.

## 4. Move both pins in one commit

On a new branch, change the commit in `uses:` and in `scanning-repo-ref` together:

```yaml
jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # vX.Y.Z
    with:
      # Keep your other inputs, including the required cloud-provider.
      scanning-repo-ref: <commit-sha>
```

`uses:` chooses the workflow, and `scanning-repo-ref` chooses the settings that it scans with. If they are different, the workflow of
one release runs with the settings of another. From `v2.3.4`, each release uses its own tag if you leave out
`scanning-repo-ref`. Earlier releases use `v1.0.0`, which is not a tag, so a file that names one of them must set it.

Find every other pin, and move it in the same pull request:

```bash
grep -rnE 'auto-code-scanning|scanning-repo-ref|scanning_repo(_ref)?:' .github/workflows
grep -n -A1 'auto-code-scanning' .pre-commit-config.yaml 2>/dev/null   # the rev: line follows
```

This includes `scanning_repo_ref` for the fix loop, and `rev:` in the pre-commit file.

If you use the fix loop, compare `.github/workflows/autonomous-fix.yml`,
`scripts/check-fix-allowlist.py` and `templates/fix-loop/autonomous-fix.yml` between the old and the new commit, with
`git diff <old-sha> <new-sha> -- <those paths>` or on GitHub. If one of them changed:

- compare the `permissions:` of each job with those of the job in your file, because a called workflow cannot raise them;
- let the reviewer read the difference in step 8;
- after the merge, repeat [the checks of the fix loop](CONSUMER-MIGRATION.md#verify).

If you do not want to review the fix loop now, move its pins in a pull request of its own, and do these checks there.

## 5. Open the pull request

Push the branch and open a pull request. The scan runs with the new version.

## 6. Record the findings after the change

Take the run of the pull request, and compare it with the run of step 3:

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

`new.tsv` has the findings that appear only with the new version, and `gone.tsv` the ones that appear only with the old version.

- If a report prints `false`, nothing is compared. A scanner failed or its report was refused, so its findings are missing and would
  look solved. `health_errors` in that file says why. Correct it and start a new run.
- Reports of releases before `v3.0.0` have no `scan_complete` field and always print `false`. Check the job and the report
  of every scanner yourself, as in [Check the result](#verify), and then run the comparison without the `if`.
- Before `v2.1.0`, Checkov wrote no report, so its findings are missing in `before.tsv`. Every Checkov line in `new.tsv` can then be an old finding.
  Write in the pull request that the old run has no Checkov report and that this part is not compared, and decide about each
  Checkov finding as if it were new.
- Before `v3.0.0`, `aggregated.json` has no secrets, so a secret in `new.tsv` can be an old one. Decide about it as if it were new.
- Older releases can leave out the last line and the fingerprint. Then a line in the two files is only a possible difference. Compare the
  fields that both reports have, and check unclear lines by hand. Do not accept or dismiss a finding only because the format changed.
- Do not add `-u` to `sort`. Two different findings can give the same line, and `sort -u` would remove one of them.
- Keep `LC_ALL=C` on every `sort` and `comm`. If you made `before.tsv` without it, sort it again with
  `LC_ALL=C sort -o before.tsv before.tsv`. If `comm` prints "not in sorted order", do not use its output.

Put `new.tsv` and `gone.tsv` in the description of the pull request, with the scanner versions of both runs. If you use
code scanning, also compare the `trivy-secrets` alerts.

## 7. Decide about each finding

Do not merge until every line of `new.tsv` has a written decision, and every line of `gone.tsv` has a written reason.

| Decision | What you do |
|---|---|
| Fix it | Correct the code, and check in a complete scan that the finding is gone |
| Record it as old | Review the finding, and make an entry in the baseline with its fingerprint |
| Approve an exception | Add an entry in the exceptions file with its fingerprint, reason, owner, approval and last day |

Both kinds of entry are for one finding: the tool, the rule, the path, the resource, the lines and the content of the source. If the source
changes, the entry stops working. Do not make the old `rule_id|file` value. See
[Exceptions and old findings](SETUP-GUIDE.md#exceptions-and-old-findings) and
[Approve an exception](SUPPRESSION-GOVERNANCE.md#who-approves-and-for-how-long). An exception for HIGH or CRITICAL needs
an approval from security, and lasts at most 180 days.

The scan of a pull request reads the exceptions from the exact base commit. So an exception in this pull request does not work yet.
Merge it first in a pull request of its own. Then update this branch from the base, so that a new run starts. Running the old run again is
not enough, because it keeps the old base commit.

Do not turn off a check to make the upgrade pass. With `v3.0.0` and later, open CRITICAL and HIGH findings fail the scan while
`fail-on-findings` is `true`, the default. A Checkov finding without a severity and an error of TFLint count as HIGH. A missing tool, a
failed job and an incomplete report fail even when the scan only reports. See
[what makes the scan fail](REUSABLE-WORKFLOWS.md#the-gate-counts-critical-and-high-only).

If you must stay on a release before `v3.0.0`, look at how it maps severities, and add two checks of your own: one that
every report is valid, and one that stops HIGH and CRITICAL findings, Trivy secrets included. A check of the reports alone does not stop
a finding.

## 8. Review and merge

The reviewer checks that all the pins name the same commit, that every line of `new.tsv` has a decision, and that every line of `gone.tsv` has a
reason. Then merge. The scan runs on the default branch.

## 9. Check the result
<a id="verify"></a>

- The run of the pull request used the new versions. Compare the summaries of the Trivy and TFLint jobs, and the first lines of the
  Checkov log, with the versions of the new release from step 1.
- Setup Scanning Tools, Trivy IaC Scan, Checkov Policy Scan, TFLint Scan and Aggregate Results all passed. Look at each one, because
  Aggregate Results runs even when a scan job fails.
- The file `checkov-results` has `checkov-results.json` in it. Before `v2.1.0`, Checkov wrote no report.
- If all the findings of one tool are in `gone.tsv`, treat that scanner as broken, until its log and its report show that it ran and that
  Aggregate Results read its findings.
- The first run on the default branch after the merge passed.

With `v3.0.0` and later, Aggregate Results already fails when a scanner failed or its report is not complete. Earlier releases,
`v2.2.0` included, can pass in that case, and can leave secrets out of the result. Upgrade those releases, or add the two checks from
step 7.

You can also look at the Trivy and TFLint reports yourself. GitHub keeps them for one day. Use the run of the pull request from step 6:

```bash
gh run download <run-id> --name trivy-results --dir after-trivy
jq -e 'has("SchemaVersion")' after-trivy/trivy-iac-results.json >/dev/null
jq -e 'has("SchemaVersion")' after-trivy/trivy-secrets-results.json >/dev/null   # check it, never print it
gh run download <run-id> --name tflint-results --dir after-tflint
jq -e '(.errors | length) == 0' after-tflint/tflint-results.json >/dev/null
```

These commands are a quick look, not a complete check of the reports. If you must keep an older release, write the full check with
`load_report()` and `validate_report()` in [scan_reports.py](../scripts/scan_reports.py) as the example. It must refuse missing or
broken reports, Checkov parsing errors, TFLint errors, and an `issues` field of TFLint that is missing or not a list. See
[how the scan checks its reports](REUSABLE-WORKFLOWS.md#scanner-health-and-secret-findings).

## Undo it
<a id="rollback"></a>

1. On a new branch, change every pin from step 4 back to the old commit. You can revert the commits that moved the pins
   (`git fetch origin pull/<N>/head` gets them if you no longer have them), or edit the pins by hand. Revert the squash commit, or use the Revert button
   of the pull request, only if the pull request changed nothing but pins. Both also remove the Terraform corrections and the baseline
   entries of step 7.
2. If you use local hooks, restore `hooks/`, `schemas/`, the shared scripts, the file of your runner and
   `.scanning/configs/` from the old release, with your own reviewed settings. Remove the baseline entries and exceptions that you added only for
   the new release.
3. Check that the run of the pull request used the old versions. Its findings do not have to match `before.tsv`, because
   the Terraform code has changed since then. Write down each difference.
4. After the review, merge.

## Next step

[Look after the set-up](consumer-repo-setup-guide.md) says what to check regularly.
