# Severity levels

Every scanner has its own words for how serious a finding is. The platform turns them into four levels: CRITICAL, HIGH, MEDIUM and LOW. This page
shows what each level blocks, and how the words of each tool are changed.

## What blocks
<a id="blocking-thresholds"></a>

| Where | What blocks |
|---------|-----------|
| Commit: starter, with pre-commit | Every Trivy secret finding |
| Commit: Lefthook, or standard and strict with pre-commit | Every secret finding from Trivy or Gitleaks, and CRITICAL Trivy findings in Terraform. With Lefthook, every Semgrep finding too |
| Push: Lefthook | Every failed Checkov check and every TFLint finding |
| Push: standard, with pre-commit | Every TFLint finding |
| Push: strict, with pre-commit | Every Trivy finding in Terraform, CRITICAL and HIGH Checkov findings, and every TFLint finding |
| Terraform scan on GitHub, every tier | CRITICAL and HIGH findings, unless an exception or the baseline covers them |
| Application code scan on GitHub, every tier | Semgrep findings of level `ERROR` (you can change this with `severity`), and CRITICAL and HIGH secrets |

A Checkov finding without a severity counts as HIGH. This table is about security scanners. Hooks for formatting, files and builds have their own rules: see
[Local checks, one by one](HOOK-REFERENCE.md).

## How each tool is mapped

The hooks and workflows use Trivy, Checkov, TFLint, Gitleaks and Snyk. Snyk is optional and needs a licence. PSScriptAnalyzer, ShellCheck and hadolint are used only by the
local result collector, `scripts/aggregate-scan-results.ps1`. No hook runs them.

| Tool | CRITICAL | HIGH | MEDIUM | LOW |
|------|----------|------|--------|-----|
| Trivy | `CRITICAL` | `HIGH` | `MEDIUM` | `LOW`, `UNKNOWN` |
| Checkov | `CRITICAL` | `HIGH`, or no value | `MEDIUM`, or any other text, such as `INFO` or `NONE` | `LOW` |
| TFLint | none | `error` | `warning`, no value or any other value | `info`, `notice` |
| Gitleaks | none | every secret | none | none |
| Snyk | `critical` | `high` | `medium` | `low` |
| PSScriptAnalyzer | none | `Error` | `Warning` | `Information` |
| ShellCheck | none | `error` | `warning` | `info`, `style` |
| hadolint | none | `error` | `warning` | `info`, `style` |

### Trivy

The scan on GitHub, `scan.py` and the baseline script refuse a report whose severity is missing, empty, in lower case or not one of the five words
above. The local result collector and the summary of a hook count such a finding as LOW.

### Checkov

Many Checkov findings have no severity, unless you use an API key for Prisma Cloud. The platform counts them as HIGH, so that missing data cannot let a finding pass.
The hook `checkov-strict` and the summaries of the hooks do the same.

### TFLint

TFLint checks for mistakes more than for security problems, so nothing from it is CRITICAL.

### Gitleaks

Gitleaks has no severity. The local result collector counts every secret as HIGH, and the `gitleaks` hook blocks on every one. The workflows on GitHub look for secrets with
Trivy, not with Gitleaks.

### Snyk

The scan on GitHub and `scan.py` refuse a report without a valid severity. The summary of a hook and the local result collector count such a finding as MEDIUM.

## Which script does the work

| Script | Used by | Tools |
|---|---|---|
| `scripts/aggregate_scan.py` | The Terraform scan on GitHub | Trivy, Checkov, TFLint, Snyk |
| `scripts/scan.py` | A scan that you start yourself, and coding agents | Trivy, Checkov, Snyk |
| `scripts/aggregate-scan-results.ps1` | The local result collector | Every tool on this page |

The two Python scripts share `scripts/scan_reports.py`. The scripts treat upper and lower case, and values that are not text, in slightly different ways. This matters only if you change the scripts or give them
reports of your own: see [severity implementation](maintainers/SEVERITY-IMPLEMENTATION.md). If this page and the code disagree, the code is right: please open an issue.

## When two tools find the same problem
<a id="cross-tool-deduplication"></a>

The local result collector joins findings with the same file, resource and category. The joined finding gets the highest level. For example, HIGH from Trivy and CRITICAL from Checkov become CRITICAL. The field
`original_severity` keeps the word of the tool. The scan on GitHub does not join findings of different tools.

## If you upgrade from an older release
<a id="upgrade"></a>

If your release is older than 3.1.4, the levels and the counts in `by_severity` change once:

- A Checkov finding without a severity is HIGH, and one with an unknown text is MEDIUM. Trivy `UNKNOWN` and TFLint `info` are LOW. If a script of yours reads `by_severity`, it can see other numbers.
- `total_findings` from the local result collector is now 1 when there is exactly one finding. Before, it was the number of fields of that finding, for example 18. `findings` is now always a list.
- Copy `scan.py` and `scan_reports.py` together. Copy `aggregate-scan-results.ps1` and `create-baseline.ps1` with `hooks/lib/common.ps1` from the same release: they stop with an error if it is older.
- Copy `hooks/` as a complete folder. A new hook with an older `hooks/lib` still blocks on findings, but its counts are wrong.

The fingerprints in your exceptions and baseline do not change.

## Next step

If a finding blocks you and it is wrong, see [Handle a false positive](FALSE-POSITIVES.md).
