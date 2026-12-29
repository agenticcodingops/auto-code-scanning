# Handle a false positive

Use this page when a scanner blocks you and you believe the finding is wrong, or you accept the
risk. A **false positive** is a finding that reports a problem that is not there.

First check that it is one. The finding names the rule: read the rule's page. If the finding
is a real password, key or token, it is not a false positive: replace it at the service that
issued it, because it may already be in another commit or on another computer.

## Find your case

The pull request check and the local checks on your computer keep separate exceptions. An exception
for one does not unblock the other.

| The finding is about | The pull request check fails | A commit or push is blocked |
|---|---|---|
| Terraform | [Record an exception](#terraform-in-the-pull-request-check) | [Change the scanner's own file](#terraform-on-your-computer) |
| C#, TypeScript or JavaScript | [Skip the file](#c-typescript-and-javascript-in-the-pull-request-check) | [Add a comment](#c-typescript-and-javascript-on-your-computer) |
| A secret | [Allow the file](#secrets) | [Allow the file](#secrets) |

If your message is not about a finding, see [Fix a scanning problem](TROUBLESHOOTING.md).

## Merge the exception first

The pull request check reads exceptions from the base branch, usually `main`. So an exception
takes effect only after it is merged. The order is always the same:

1. Put the exception in a pull request of its own, get it reviewed and merge it.
2. Update your blocked branch from the base branch. That starts a new check.

<p align="center">
  <img src="images/exception-reaches-main-first.svg" width="520" alt="An exception must reach main first. Your pull request is blocked by a finding that you want to accept. Make a new branch from main that holds only the exception. A person reviews the exception. Merge it into main. Update the blocked branch from main. A new scan reads the exception, and the check is green.">
</p>

Running the old check again does not help: it keeps the old base commit.

If the finding is already on the base branch, the exception's own pull request fails for the
same finding. Someone who may merge past a failed check then has to merge it.

## Terraform in the pull request check

The exceptions file is `.scan-suppressions.yaml` in the root of your repository. One entry
approves one finding, for at most 180 days. It is tied to the exact contents of the source
file, so any change to that file ends the exception.

If you have a `scan-config.yaml` that sets `suppressions.file`, the scan reads that file
instead. Use its path wherever this guide says `.scan-suppressions.yaml`.

You need the [GitHub CLI](https://cli.github.com/) (`gh`), `jq` and, to check the file, Python
3.11 or later. You do not need the local checks.

### 1. Get the finding's fingerprint

A **fingerprint** identifies one finding. Take it from the scan's own result, which GitHub keeps
for one day:

```bash
# In the branch of the blocked pull request. Copy the databaseId of the Terraform scan's newest run.
gh run list --event pull_request --commit "$(git rev-parse HEAD)" \
  --json databaseId,workflowName,createdAt,conclusion
gh run download <run-id> --name aggregated-results --dir scan-result
# severity, tool, rule, file, first line, fingerprint
jq -r '.findings[] | select((.suppressed or .baseline) | not)
       | [.severity, .tool, .rule_id, .file, .line, .fingerprint] | @tsv' scan-result/aggregated.json
```

You see one line for each finding:

```text
HIGH	checkov	CKV_AWS_24	main.tf	1	v1:231187951218e4912ebe4209681b7c8cfb6b6f974c2a2da3ca8f73d24bfdd702
```

### 2. Write the entry

On a new branch from the base branch, create `.scan-suppressions.yaml`, or add to the file you
have. Copy `rule_id`, `tool`, `fingerprint` and `severity` from step 1:

```yaml
schema_version: "2.0"
settings:
  max_expiry_days: 180
  require_security_approval: [CRITICAL, HIGH]
  review_frequency_days: 90
checkov_suppressions:
  - rule_id: "CKV_AWS_24"
    tool: "checkov"
    fingerprint: "v1:231187951218e4912ebe4209681b7c8cfb6b6f974c2a2da3ca8f73d24bfdd702"
    severity: "HIGH"
    reason: "Why this finding does not matter here"
    owner: "team@example.com"
    approved_by: "security@example.com"   # required for CRITICAL and HIGH
    approved_date: "2026-11-02"
    expires_date: "2026-12-02"
    ticket: "SEC-123"
```

TFLint findings go under `tflint_suppressions` in the same way, and Trivy findings under
`trivy_suppressions`. For a Trivy Terraform finding,
[check your version first](#trivy-terraform-findings). Every field is explained in
[Approve an exception](SUPPRESSION-GOVERNANCE.md#registry-format).

### 3. Check the file

Do not skip this. The pull request that adds the file does not test it, because the check still
reads the old base branch. After the merge, a mistake in it fails every scan.

If you have the local checks, run
`python scripts/validate-suppressions.py .scan-suppressions.yaml --ci`. Otherwise use a
temporary copy of the platform, outside your repository:

```bash
git clone --depth 1 https://github.com/agenticcodingops/auto-code-scanning.git ../acs-check
python3 -m venv ../acs-check-venv
../acs-check-venv/bin/python -m pip install PyYAML==6.0.3   # Windows: ../acs-check-venv/Scripts/python
../acs-check-venv/bin/python ../acs-check/scripts/validate-suppressions.py .scan-suppressions.yaml --ci
```

Expect exit code 0. Warnings are allowed; a line that starts with `ERROR` is not. The codes are
explained in [Fix a scanning problem](TROUBLESHOOTING.md#suppression-validation-errors). You can delete
both folders afterwards.

### 4. Merge it, then update your branch

Merge the exception, then update the blocked branch from the base branch. In the new pull request
comment, **Suppressions applied** has gone up by one, and the finding is gone.

To undo it, remove the entry in a pull request. The finding comes back in the next check.

### Trivy Terraform findings

From version 3.2.0, the exceptions file accepts the rule name as Trivy reports it, for example
`AWS-0107`. Copy it from step 1. If an old entry says `AVD-AWS-0107` and the finding is still
there, replace its `rule_id` and `fingerprint` with the values from step 1.

In version 3.1.7 and earlier, the exceptions file accepts a Terraform rule name only if it
starts with `AVD-`, which does not match what Trivy 0.76.2 reports. Upgrade, or record the finding in the
**baseline**: a list of findings that you have reviewed and accepted.

A baseline entry has no owner, approver or expiry date, so write those in the pull request. This
creates the file. If `.scan-baseline/baseline.json` already exists, add the entry to its
`entries` list instead:

```bash
mkdir -p .scan-baseline
jq --arg id "<fingerprint from step 1>" '{schema_version: "2.0", entries: [.findings[]
     | select(.fingerprint == $id)
     | {fingerprint, tool, rule_id, file, resource, line, end_line, severity}]}' \
  scan-result/aggregated.json > .scan-baseline/baseline.json
```

Check that `entries` holds exactly the finding you mean, then continue with
[step 4](#4-merge-it-then-update-your-branch). The comment counts it under **Baseline filtered**.

### Turn off a Checkov rule for the whole repository

If a Checkov rule never fits your project, name it in the workflow file, under `with:`. Separate
several rules with commas and no spaces:

```yaml
      checkov-skip-checks: "CKV_AWS_24"
```

This works at once, in the pull request that adds it. It hides every finding of that rule, now and
later, so review it like any security decision.

## C#, TypeScript and JavaScript in the pull request check

The hosted scan ignores `nosemgrep` comments, and only the Terraform scan reads the exceptions file.
So you cannot approve one line. You have two choices:

- Change the code so that the rule no longer matches. Prefer this.
- Skip the whole file. Semgrep then finds nothing in it, not even a new, real problem.

To skip a file, create `.semgrepignore` in the root of your repository. It uses the same patterns
as `.gitignore`:

```text
# Semgrep's own list. Keep it: this file replaces it.
build/
vendor/
dist/
*.min.js
.env/
.tox/
node_modules/
.npm/
.yarn/
.venv/
_opam/
_build/
_cargo/
test/
tests/
testsuite/
*_test.go

# Generated client: rule <rule name> does not apply. Reviewed in <pull request>.
src/generated/client.ts
```

Without the first part, Semgrep starts to scan folders such as `tests/`, and you can get new
findings there.

Merge the file first, then update your branch. The local checks do not read
`.semgrepignore`. To undo it, remove the line in a pull request.

## Secrets

Use this only for a value that is not a secret, such as a documented sample key. Prefer to
change the value so that it no longer looks like a key.

Trivy looks for secrets in the pull request check and at commit. Create `trivy-secret.yaml` in
the root of your repository. `path` is a regular expression:

```yaml
allow-rules:
  - id: documented-sample-key
    description: Sample key from the vendor's public documentation
    path: ^docs/sample\.ini$
```

Keep `^` and `$`: without them the rule also covers every longer path that contains this one. The
path starts at the root of your repository. If your workflow sets `scan-directory`, the pull request
check starts at that folder instead, so add a second entry with the path from there.

Trivy then reports no secret in that file, so name one file, not a folder. Your commits use the
file at once. The pull request check uses it after it is merged to the base branch.

Gitleaks also looks for secrets, but only at commit. It reads `.scanning/configs/.gitleaks.toml`:

```toml
[extend]
useDefault = true

[[allowlists]]
description = "Sample key from the vendor's public documentation"
paths = ['''^docs/sample\.ini$''']
```

Keep `useDefault = true`. Without it, Gitleaks uses none of its own rules.

## Terraform on your computer

The local checks do not read the exceptions file or the baseline. Each scanner has its own file in your
repository. An entry hides every finding of that rule, so remove it when you no longer need it:

| Local check | File | Entry |
|---|---|---|
| `trivy-iac-critical`, `trivy-iac-full` | `.scanning/configs/.trivyignore` | The rule name on a line of its own, for example `AWS-0107` |
| `checkov`, `checkov-strict` | `.scanning/configs/.checkov.yaml` | The rule name in the `skip-check:` list |
| `tflint` | The external file that `SCAN_TFLINT_CONFIG` names | A `rule` block with `enabled = false` |

Commit a change to `.trivyignore` or `.checkov.yaml`: the push checks read these two from the commits you push. If a commit is blocked, stage
`.trivyignore` together with your change: `trivy-iac-critical` reads the staged file, not the one on disk. The TFLint file is
outside the repository, so there is nothing to commit: change it on each computer. Set-up replaces
`.checkov.yaml` each time it runs, so check your entries after an upgrade.

## C#, TypeScript and JavaScript on your computer

Put a comment with the rule's full name on the line directly above the finding. Write the reason
in a comment of its own: the rule's comment must start with `nosemgrep:`.

```js
// The input comes from a fixed list.
// nosemgrep: javascript.lang.security.audit.code-string-concat.code-string-concat
eval(expression);
```

The local check then passes. The pull request check ignores the comment: if the rule also blocks
there, see [the pull request check](#c-typescript-and-javascript-in-the-pull-request-check).

To skip generated files, use
[`semgrep_hook_exclude`](HOOK-REFERENCE.md#excluding-staged-files-from-semgrep) in
`scan-config.yaml`. It works from version 3.2.0. With v3.1.7 or older it has no effect.

A baseline does not help here: the local hooks and the application scan on GitHub do not read it. It is only for the Terraform scan on
GitHub and for `scripts/scan.py`. If you have many old Terraform findings, see
[Exceptions and old findings](SETUP-GUIDE.md#exceptions-and-old-findings).

## Next step

[Approve an exception](SUPPRESSION-GOVERNANCE.md) says who may approve one, and for how long.
