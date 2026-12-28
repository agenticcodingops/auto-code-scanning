# Use the checks with a coding agent

A coding agent can run a scan itself, read the result as JSON, correct what it can, and scan again. This page describes
`scripts/scan.py`, the command for that. It scans Terraform.

You need a repository where set-up has run, with Checkov and Trivy: see [Scan on your own computer](QUICK-START-5MIN.md).

There are three ways to use the checks with an agent:

| What you want | What to use |
|---|---|
| Claude Code sees a problem right after an edit | [Check edits in Claude Code](../templates/claude/README.md) |
| Any agent runs a complete Terraform scan and reads the result | This page |
| An agent proposes a fix on a pull request | [Let an agent propose a fix](FIX-LOOP.md) |

An agent that commits and pushes also starts the normal local hooks.

## 1. Run a scan

```bash
python scripts/scan.py --format json --severity CRITICAL,HIGH
```

The command scans the current folder with Trivy and Checkov, and writes the result to `.scanning/last-scan.json`. To scan one folder, add
its name: `python scripts/scan.py terraform/`.

## 2. Read the result

Read these three things in this order:

1. The exit code. `0` means that no finding is left to correct: there is none, or step 3 corrected them all. `1` means that at least one
   finding is left. `2` means that the scan did not finish, for example because a tool failed or the report could not be written. Never
   treat `2` as a clean result.
2. `scan_complete`. It must be `true` before the numbers mean anything.
3. `summary.total_findings`, and then the list `findings`.

```json
{
  "schema_version": "1.0",
  "scan_id": "a1b2c3d4-e5f6-4890-abcd-ef1234567890",
  "scan_timestamp": "2026-11-07T01:11:19Z",
  "scan_directory": "/absolute/path/to/consumer",
  "tools_executed": [
    "trivy"
  ],
  "duration_ms": 9742,
  "auto_fix_applied": false,
  "auto_fix_count": 0,
  "summary": {
    "total_findings": 0,
    "by_severity": {
      "CRITICAL": 0,
      "HIGH": 0,
      "MEDIUM": 0,
      "LOW": 0
    },
    "by_tool": {},
    "fixable": 0,
    "unfixable": 0
  },
  "findings": [],
  "scan_complete": true
}
```

| Field of a finding | What it tells the agent |
|-------|-------|
| `rule_id` | The rule of the scanner |
| `file` and `line` | Where to change the code |
| `remediation` and `remediation_url` | How to correct it, and where to read more |
| `fixable` | Whether step 3 can correct it |
| `fixed` | Whether step 3 has corrected it |
| `fingerprint` | The exact value that an exception needs |

`auto_fix_count` in the main part says how many findings were corrected. `schemas/last-scan.schema.json` describes the whole format.

## 3. Correct what can be corrected

```bash
python scripts/scan.py --auto-fix --format json
```

This runs Checkov with `--fix`, which changes your Terraform files. Look at the changes with `git diff` before you commit them. `fixed` shows
which findings were corrected.

## 4. Scan again

Run the command of step 1 again, and compare the list `findings` with the one from before. A finding that step 3 corrected must be gone. If
nothing could be corrected by itself, the number stays the same, and that is not an error.

## 5. Decide about the rest

For each finding that is left, the agent can:

- change the code by hand, with `remediation` as the guide;
- ask a person;
- propose an exception, if the finding is wrong or the risk is acceptable. A person must approve it: see
  [Handle a false positive](FALSE-POSITIVES.md).

For many old findings, `scripts/create-baseline.ps1` makes a baseline. A person must review that too: see
[Exceptions and old findings](SETUP-GUIDE.md#exceptions-and-old-findings).

## All options

| Option | Default | What it does |
|----------|---------|-------------|
| `directory` | `.` | The folder to scan. Write it without an option name |
| `--format` | `text` | `text` or `json` |
| `--severity` | `CRITICAL,HIGH` | The severities to report, with commas |
| `--auto-fix` | Off | Runs Checkov with `--fix` |
| `--output-file` | `.scanning/last-scan.json` | Where to write the JSON |
| `--cloud-provider` | Detected | `aws`, `azure` or `gcp` |
| `--tools` | `trivy,checkov` | The tools to run, with commas |
| `--skip-baseline` | Off | Also shows the findings in the baseline |
| `--skip-suppressions` | Off | Also shows the findings with an exception |
| `--allow-legacy-exceptions` | Off | Accepts exceptions and baselines in format 1.0. Use it only during a reviewed [move to the new format](CONSUMER-MIGRATION.md#scan-policy-and-occurrence-approval-migration) |
| `--policy-root` | None | The path to a separate, trusted copy of the base branch. The exceptions and the approved comments in the code come from there |

Findings with an entry in `.scan-suppressions.yaml` or `.scan-baseline/baseline.json` are not in the report and not in the numbers. To see every
finding, add `--skip-suppressions --skip-baseline --severity CRITICAL,HIGH,MEDIUM,LOW`.

## How the cloud is chosen

Without `--cloud-provider`, the command looks for settings of one cloud in `.scanning/configs/`, and then for `provider` blocks in the `.tf` files. The
scan on GitHub never guesses: there you always set `cloud-provider`.

## The report file

The local hooks also write to `.scanning/last-scan.json`, and the last one wins. After a commit, the file has the result of the last hook, not
of all. So an agent that needs a complete result must run `scan.py` itself. The reports share their main fields, but some other fields are different: see
[the report file of the hooks](HOOK-REFERENCE.md#the-report-file).

## Next step

Before you let an agent push code, read [Security model](SECURITY-MODEL.md).
