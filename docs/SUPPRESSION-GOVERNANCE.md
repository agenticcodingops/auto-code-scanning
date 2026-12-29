# Approve an exception

An **exception** (the files call it a suppression) is a reviewed decision to accept one
finding instead of fixing it. This page is for the people who approve exceptions. It says who
approves one, for how long, and what each field of the file means.

To write an exception step by step, use [Handle a false positive](FALSE-POSITIVES.md) first. You then
have an entry in `.scan-suppressions.yaml`, in a pull request of its own.

A **baseline** is a different file. It records the findings that were already there when you started to
scan, so that only new findings block. Both files are in your repository, and you review them like code.

## Who approves, and for how long

1. Check that the entry names one finding, gives a specific reason and an owner, and has a tracking ticket.
2. For a HIGH or CRITICAL finding, a security reviewer approves the entry before it is merged into
   the protected branch.
3. Check the dates. An exception lasts at most 180 days.
4. Check that the file is valid. Run `python scripts/validate-suppressions.py <path> --ci`, with the path
   that is set in `suppressions.file`.
5. Merge the pull request. The exception takes effect only now.
6. Review the whole file every three months. Renew an entry only after you have read the current code
   again. Remove an entry when the finding is fixed, and move it to `suppression_history` to keep
   a record.

Without a path, the script in step 4 checks `.scan-suppressions.yaml`. It ends with exit code 0 when that
file does not exist. If your repository has only the pull request check, it does not have this script: run
it from [a temporary copy of the platform](FALSE-POSITIVES.md#3-check-the-file).

The local checks and the pull request check use the same validator. Neither can prove who approved an
entry: the file holds only a name. The review of the pull request is the real approval, so protect the
branch.

## Registry format

The file that counts is the one that `suppressions.file` in `scan-config.yaml` names. Without that setting,
it is `.scan-suppressions.yaml` in the root of the repository. On a pull request, the scan reads
it from the base commit. The local checks validate the same path. This page describes format 2.0, which the
file names in `schema_version`.

```yaml
schema_version: "2.0"
settings:
  max_expiry_days: 180
  require_security_approval: [CRITICAL, HIGH]
  review_frequency_days: 90
checkov_suppressions:
  - rule_id: "CKV_AWS_19"
    tool: "checkov"
    fingerprint: "v1:<64 lowercase SHA-256 hex characters from the scan report>"
    severity: "HIGH"
    reason: "Reviewed business justification for this occurrence"
    owner: "team@example.com"
    approved_by: "security@example.com"
    approved_date: "2026-11-02"
    expires_date: "2026-12-02"
    ticket: "SEC-123"
    file_pattern: "terraform/*.tf"
trivy_suppressions: []
tflint_suppressions: []
gitleaks_suppressions: []
snyk_suppressions: []
suppression_history: []
```

These fields are required: `rule_id`, `tool`, `fingerprint`, `severity`, `reason`
(at least 10 characters), `owner`, `approved_date` and `expires_date`.
`file_pattern` and `ticket` are optional.

`approved_by` is required for HIGH and CRITICAL, and for any other level in
`settings.require_security_approval`. That setting can add levels, but it cannot remove HIGH and CRITICAL.
A finding that the scan reports as HIGH or CRITICAL needs the approver even if its entry declares a lower severity.
The levels that you add are compared only with the severity in the entry.

Trivy entries accept the built-in lowercase secret rules, such as `aws-access-key-id`, and
Terraform rules that start with `AVD-`. From version 3.2.0 they also accept Terraform
rules as current Trivy reports them, such as `AWS-0107`. Each entry needs the exact
fingerprint. Version 3.1.7 and earlier reject `AWS-0107`: there, record
[the finding in the baseline](FALSE-POSITIVES.md#trivy-terraform-findings).

A tool section that is `null` counts as empty. The validator has the option `--warning-days`, and
the PowerShell wrapper has the same option as `WarningDays`.

Write dates as year-month-day. The approval date cannot be in the future, and the expiry date cannot be before
the approval date. The time between them cannot be more than 180 days, or a stricter limit that you set.
The entry is valid through its expiry date, in the local time zone of the computer that
runs the validator. The pull request check rejects a file with an expired entry. The local validator
warns when you ask it to check expiry dates.

### What a fingerprint covers

A fingerprint identifies one finding. It covers:

- the scanner and the rule;
- the file, as a path from the root of the repository, with `/` and case-sensitive;
- the resource address, or nothing if the scanner gives none;
- the first and the last line;
- the contents of the whole file, with Windows line endings changed to LF.

So any change to that file ends the exception, and someone must review it again. A finding in a file that cannot be
read, that is outside the repository, or that has no line number gets no fingerprint and
cannot have an exact exception. `file_pattern` can limit an entry further, but never widen it.

One entry covers one finding. Another resource, place, file, content or tool needs an entry of its own. The
validator rejects two equal exceptions. A baseline can hold the same record more than once, and
each record covers one finding.

For scripts that must compute the same value: it is `v1:` and the SHA-256 of canonical JSON in UTF-8
(`sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=True`) with exactly the keys `tool`, `rule_id`,
`file`, `resource`, `line`, `end_line` and `content_sha256`. If the scanner gives no last line, `end_line` is the same as `line`, and without
a resource, `resource` is an empty text. `content_sha256` is the SHA-256 of the file after each CRLF is changed to LF. `scripts/scan_policy.py` is the one implementation. The
workflow, the local scanner and the baseline script all use it.

### What the validator checks

`hooks/validate-suppressions.py` and `scripts/validate-suppressions.py` use the
same validator. One error rejects the whole file.

| Code | What it checks |
|---|---|
| V-001 | The structure of the document and its sections |
| V-002 | The format version |
| V-003 | The required fields |
| V-004 | That the tool matches its section |
| V-005 | The dates |
| V-006 | The expiry |
| V-007 | The approver, where one is required |
| V-008 | Two entries for the same finding |
| V-009 | The rule name |
| V-010 | The fingerprint and its version |

Warnings do not reject the file. They cover an expiry date that is near, a missing ticket and the form of the owner's
email address.

### The baseline file

`.scan-baseline/baseline.json` has `schema_version: "2.0"` and an `entries` list.
Every entry has the same kind of `fingerprint` as an exception. The script that creates the file also
keeps the scanner, rule, path, lines, resource and severity, so that you can read it. Do not compute a key of your own from
the rule and the path.

`scripts/create-baseline.ps1` creates the file. Read its warnings before you commit the result. It skips
a scanner that is not installed and still replaces the baseline, without that scanner's entries. The
default run of all tools does the same with TFLint when `SCAN_TFLINT_CONFIG` is not set. With
`-Tool tflint`, or when that variable names a missing file, the script stops with an error.

## When an exception takes effect

On a pull request, the scan reads its settings files from the exact base commit: `scan-config.yaml` with the choice of languages, the
scanner settings and ignore files, the exceptions file and the baseline. So a change to one of them counts only after it is
merged into the protected branch. A scan of a push reads them from the pushed commit.

The inputs under `with:` in your workflow file, such as `languages` and `fail-on-findings`, are different: a change to them already counts in the pull
request that makes it. So let a reviewer approve each change to your workflow files.

A scanner job that fails, a report that is missing or not valid, and a report that cannot be written all stop the
check, whatever the findings are. `fail-on-findings: false` relaxes only the limit on findings. It never lets an
unfinished scan pass.

## Comments in Terraform code

A Terraform comment `#checkov:skip=<ID>:<reason>` counts only if the same comment is already in the base commit, on
the same resource in the same file. You do not need an entry in the exceptions file for it. If the resource moves to
another line, or other code in the file changes, the comment still counts.

A comment that a pull request adds or changes does not hide the finding. That covers a new check name, reason,
resource or file. The finding needs an entry in the exceptions file on the base branch first. If you delete a
comment, the check is active again.

When the matcher cannot be sure, the finding stays. The exact rules for complicated files, modules and local scans are in
[Comments that were already reviewed](CONSUMER-MIGRATION.md#trusted-base-inline-skip-migration). A Checkov finding without a
severity counts as HIGH.

The scan of C#, TypeScript and JavaScript ignores comments that skip a rule.

## If your file has an older format

A file from before format 2.0 has entries without a fingerprint, and the scan does not accept them.
[Move your exceptions to the new format](CONSUMER-MIGRATION.md#scan-policy-and-occurrence-approval-migration) has the
steps.

## Next step

[Look after the set-up](consumer-repo-setup-guide.md) says what else to check regularly.
