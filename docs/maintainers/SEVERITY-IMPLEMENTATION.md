# Severity implementation (maintainers)

Where the severity rules live in the code, and the differences between the scripts that are
kept on purpose. The rules themselves are in [severity mapping](../SEVERITY-MAPPING.md).

## Where the logic lives

The severity normalization logic is implemented in:
- `scripts/aggregate_scan.py` -- the CI aggregator; covers Trivy, Checkov, tflint and Snyk, and gates on CRITICAL and HIGH
- `scripts/scan_reports.py` (`normalize_severity`, `count_by_severity`) -- shared by CI, `scan.py` and baseline finalization
- `hooks/lib/common.sh` and `hooks/lib/common.ps1` -- normalized summary counts and detail labels
- `scripts/aggregate-scan-results.ps1` (`Get-NormalizedSeverity` function) -- covers Trivy, Checkov, tflint, Gitleaks, Snyk, PSScriptAnalyzer, ShellCheck, hadolint

The code is the authoritative source. If the documentation and the code disagree, the code wins; please open an issue.

## Compatibility exceptions

Normalization itself does not fold letter case. CI retains its Checkov uppercase
conversion, while `scan.py` treats lowercase Checkov strings as MEDIUM. Bash
summaries retain case-sensitive comparisons; PowerShell comparisons remain
case-insensitive. TFLint in CI retains its case-sensitive source mapping.

Non-string handling is also retained: truthy numeric or list Checkov severities
fail in CI's uppercase conversion; `scan.py` maps a number to MEDIUM and rejects
an unhashable list during mapping. Falsy Checkov values retain the existing HIGH
fallback in those parsers. Baseline finalization preserves supplied non-string
metadata; severity is not part of occurrence identity. Its PowerShell summary
retains the existing failure on a numeric severity, or on a list holding a non-text
value; a list of strings succeeds, as before. PowerShell reporting
casts scalar metadata to text and compares case-insensitively; a singleton
`["HIGH"]` therefore still matches HIGH. Bash summaries use typed, case-sensitive
comparisons, with non-string values assigned the tool's fallback bucket. No
validator is relaxed.
