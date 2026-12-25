# AI Agent Integration Guide

How to integrate automated agents with the security scanning solution.

> **Two layers.** The platform scans and, optionally, fixes. **Layer A** is scanning (Terraform *plus* app-code: C#/.NET,
> TypeScript/JS, SQL). **Layer B** is an optional **agentic fix-loop**. For agents,
> the two most important parts are the **in-session Claude Code bundle**
> (`templates/claude/`, which self-corrects edits *inside the session*) and the
> **CI fix-loop** (`.github/workflows/autonomous-fix.yml`). The `scan.py` interface
> is described below. Project settings live in one file, `scan-config.yaml`.
> **Pin consumers to a release tag or a SHA — never `@main`.** The current release is in [VERSION-PINNING.md](VERSION-PINNING.md).

## Overview

The scanning solution provides several integration paths:

1. **Pre-commit / Lefthook hooks**: Run automatically on `git commit` / `git push`
   (developer workflow). Lefthook is the default local runner; pre-commit
   remains a supported alternative. Both call the same `hooks/dispatcher.sh` scripts.
2. **scan.py**: Programmatic scanning interface for automated agents (agent workflow)
3. **In-session Claude Code bundle** (`templates/claude/`): hooks that scan an agent's
   edits *inside the same session* so Claude self-corrects before committing (Layer A/B
   bridge — see [In-Session Self-Correction](#in-session-self-correction-claude-code-bundle))
4. **CI fix-loop** (`autonomous-fix.yml`): an opt-in, hardened workflow where an agent
   proposes a minimal fix for a labelled PR (Layer B — see [CI Fix-Loop](#ci-fix-loop-autonomous-fixyml))

Both paths share core structured JSON fields, with different optional metadata. Use [the hook report contract](HOOK-REFERENCE.md#json-output)
for `.scanning/last-scan.json` and the `scan.py` output described below.

## scan.py Usage

### Basic Scanning

```bash
# Scan current directory with default settings
python scripts/scan.py

# Scan a specific directory
python scripts/scan.py terraform/

# JSON output for programmatic consumption
python scripts/scan.py --format json

# Filter by severity
python scripts/scan.py --severity CRITICAL,HIGH

# Specify cloud provider (auto-detected by default)
python scripts/scan.py --cloud-provider aws
```

### Auto-Fix Workflow

```bash
# Scan and apply Checkov auto-fixes
python scripts/scan.py --auto-fix

# Scan with auto-fix, output JSON for agent consumption
python scripts/scan.py --auto-fix --format json
```

When `--auto-fix` is specified:
1. Checkov runs with the `--fix` flag
2. Fixable findings are remediated in-place (Terraform files modified)
3. The report indicates which findings were fixed vs. unfixable
4. The agent can then commit the fixes and re-scan

### All Options

| Argument | Default | Description |
|----------|---------|-------------|
| `directory` | `.` | Directory to scan (positional) |
| `--format` | `text` | Output format: `text` or `json` |
| `--severity` | `CRITICAL,HIGH` | Comma-separated severity filter |
| `--auto-fix` | off | Apply Checkov `--fix` for fixable findings |
| `--output-file` | `.scanning/last-scan.json` | JSON output file path |
| `--cloud-provider` | auto-detect | `aws`, `azure`, or `gcp` |
| `--tools` | `trivy,checkov` | Comma-separated list of tools to run |
| `--skip-baseline` | off | Ignore baseline filtering |
| `--skip-suppressions` | off | Ignore suppression filtering |
| `--allow-legacy-exceptions` | off | Accept schema 1.0 suppressions and baselines during a reviewed migration only (see [suppression governance](SUPPRESSION-GOVERNANCE.md#scan-policy-and-occurrence-approval-migration)) |
| `--policy-root` | none | Path to a separate checkout of the trusted base, used for exceptions and inline-skip approval; CI supplies the protected base |

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | No findings above threshold |
| `1` | Findings detected above threshold |
| `2` | Tool error: scan incomplete; callers must not treat it as clean |

## JSON Output Format

scan.py writes results to `.scanning/last-scan.json` (configurable via `--output-file`). The schema is defined in `schemas/last-scan.schema.json`.

### Example Output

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

### Key Fields for Agents

| Field | Usage |
|-------|-------|
| `scan_complete` and process exit | Confirm scan health before interpreting finding counts |
| `summary.total_findings` | Count returned findings in a complete scan |
| `auto_fix_count` | Number of findings automatically remediated |
| `findings[].fixable` | Whether the agent can auto-fix this finding |
| `findings[].fixed` | Whether auto-fix was already applied |
| `findings[].file` + `findings[].line` | Exact location for manual remediation |
| `findings[].remediation` | Human-readable fix guidance |
| `findings[].remediation_url` | Link to detailed documentation |
| `findings[].rule_id` | Identifier for the scanner rule |
| `findings[].fingerprint` | Exact occurrence identity for schema-2.0 approvals |

## Typical Agent Workflow

### 1. Initial Scan

```bash
python scripts/scan.py --format json --severity CRITICAL,HIGH
```

### 2. Read Results

Parse `.scanning/last-scan.json` and categorize findings:
- **Fixable**: `fixable == true` -- can be auto-remediated
- **Unfixable**: `fixable == false` -- requires manual intervention or suppression

### 3. Auto-Fix

```bash
python scripts/scan.py --auto-fix --format json
```

Review `fixed` field in each finding to confirm remediation.

### 4. Verify Fixes

```bash
python scripts/scan.py --format json --severity CRITICAL,HIGH
```

Confirm `summary.total_findings` decreased after fixes.

### 5. Handle Remaining Findings

For unfixable findings, the agent can:
- Add entries to `.scan-suppressions.yaml` (with business justification)
- Create baseline entries via `scripts/create-baseline.ps1`
- Flag for human review

## In-Session Self-Correction (Claude Code bundle)

The **core feature for autonomous Claude Code loops** is the in-session bundle in
`templates/claude/`. `setup-scan-fix` copies it into a consumer
repo as `.claude/settings.json` + `.claude/hooks/`. It scans the agent's own edits
*as it makes them* so Claude fixes findings **in the same session**, before anything
is committed — no PR round-trip required.

`.claude/settings.json` wires two Claude Code hooks. Setup installs the PowerShell 7
(`pwsh`) version on Windows and the Bash version on macOS and Linux, and leaves an
existing `.claude/settings.json` unchanged:

| Hook | Matcher / fires | What it does | Exit code |
|------|-----------------|--------------|-----------|
| **PostToolUse** | `Write\|Edit\|MultiEdit` | Scans **only the edited file** by language — Semgrep `p/csharp` for `.cs`, `p/typescript` for `.ts/.tsx/.js/.jsx` — plus a single-file secret check (`trivy fs --scanners secret`) on every edit | `2` = surface findings on stderr so Claude self-corrects in-session; `0` = nothing found, or the scanner is not installed |
| **Stop** | when Claude tries to finish | Runs the shared `scripts/scan-and-fix.{ps1,sh}` (default scan type `secrets`) as a **final gate**, guarded by `stop_hook_active` so it blocks **at most once** per stop-chain (no loops) | `2` = block "done", list findings; `0` = allow finishing |

The hooks are deliberately **thin** — they route to the right tool/ruleset and the
heavy logic lives in the versioned shared scripts (`scripts/scan-and-fix.{ps1,sh}`
and `hooks/`). Commit/push security hooks block incomplete scans by default.
Editor feedback is a separate early signal and does not establish a complete scan.
Secret feedback exposes rule/location/count metadata rather than raw matched values.

### How an agent experiences it

1. Claude writes/edits a `.cs` or `.ts` file.
2. **PostToolUse** scans just that file. If Semgrep or the secret check finds an
   issue, the hook exits `2` and the findings are fed back to Claude on stderr —
   Claude reads them and edits again, looping until the file is clean.
3. When Claude signals it's done, **Stop** runs the shared `scan-and-fix` secret
   gate over the working tree. On findings it exits `2`, blocks completion, and
   writes machine-readable findings to `.claude/scan-findings.json` for the agent
   to act on. `stop_hook_active` ensures this can only block once.

### Escape hatches (for noisy local environments)

| Env var | Effect |
|---------|--------|
| `CC_SKIP_SEMGREP_HOOK=1` | Skip the per-file Semgrep scan in PostToolUse |
| `CC_SKIP_SECRET_HOOK=1` | Skip the per-file secret scan in PostToolUse |
| `CC_STOP_SCAN_TYPE=secrets\|semgrep\|terraform\|all` | Choose the Stop gate scan (default `secrets`) |
| `SEMGREP_RULESET_CSHARP` / `SEMGREP_RULESET_TYPESCRIPT` | Override the ruleset (e.g. point at custom rules) |

> Keep `.claude/settings.json` and `.claude/hooks/` in the **consumer** repo. They
> are listed in `fix_loop.gated_paths`, so the autonomous CI fix-loop can never
> modify them.

## CI Fix-Loop (autonomous-fix.yml)

`.github/workflows/autonomous-fix.yml` is a reusable (`workflow_call`) **Layer B**
workflow: an agent proposes the minimal code change that resolves genuine flagged defects
on a PR, then the workflow re-verifies and pushes it. It is **off by default** and needs
`fix_loop.enabled: true` in `scan-config.yaml` on the base branch. A trusted review or
review comment starts it on a PR labelled `ai-autofix`; adding the label alone starts
nothing. A manual `workflow_dispatch` starts it for a given PR without the label.

It is a hardened **split-job design** that deliberately breaks the "lethal trifecta"
(untrusted input + write credentials + egress never share a job), and runs the PR's own
code only in a job that holds no secret:

| Job | Context | Token | What it does |
|-----|---------|-------|--------------|
| **analyze** | untrusted PR/review text | **read-only**, no push creds; model credentials in the agent step only | Runs `claude-code-action` with a scoped tool allowlist that runs no build, test or package command; treats every PR/review/issue comment as **untrusted data** (never as instructions); emits a vetted **patch artifact** and its SHA-256 only |
| **verify** | the PR's code + the patch | read-only, **no secrets** | Runs the base-sourced `build_verify_cmd`; hands the push job nothing but its pass/fail result |
| **apply-and-push** | trusted artifact only; runs no project code | `AUTOFIX_TOKEN` (push step) | Checks the artifact digests, builds one tree from the **exact analyzed SHA** + patch, re-enforces the allowlist gate via `scripts/check-fix-allowlist.py` and the **secret scan** on added/modified fix files from that tree, commits it with `.fix-attempts` bumped, and pushes that commit with hooks off |
| **flag-human-review** | — | issues/PR write | Labels `needs-human-review` and comments on cap / gate / failure |

Key guarantees for an agent operating in this flow:

- **Allowlist, not denylist**: only files under `fix_loop.allowlist_paths` may be
  auto-fixed, and any path matching a `fix_loop.gated_paths` substring
  (`auth`, `payment`, `crypto`, `.github/`, `.claude/`, `hooks`, `scripts/`, …) is
  **never** auto-fixed even inside an allowlisted dir. A patch touching, e.g.,
  `.github/` is gated → `needs-human-review`.
- **Hard iteration cap**: `fix_loop.max_iterations` (tracked in `.fix-attempts`).
  On cap the PR is flagged `needs-human-review` instead of looping forever.
- **`claude-code-action` is SHA-pinned to v1.0.148**. CVE-2025-66032 /
  GHSA-xq4m-mc3c-vvg3 is a Claude Code CLI flaw (fixed in CLI 1.0.93), unrelated to the
  action's own version; see [VERSION-PINNING.md](VERSION-PINNING.md#the-centralized-claude-code-action-pin-layer-b). This pin is the single source of
  truth and must match `fix_loop.claude_code_action_ref`.

The full threat model and the split-job rationale are in
[SECURITY-MODEL.md](SECURITY-MODEL.md).

### One-file configuration

Both layers read their project settings from **one file, `scan-config.yaml`**:

- `languages.*` — `enabled` selects hosted Semgrep for `csharp` / `typescript` and the C#
  on-demand scan, and scopes setup verification; it does not switch local hooks on or off.
  The `csharp` block carries `build.solution` / `build.working_dir` so the dotnet path is
  solved by config, never hardcoded.
- `fix_loop.*` — `enabled`, `human_review_label`, `max_turns`,
  `max_iterations`, `allowlist_paths`, `gated_paths`, `claude_code_action_ref`,
  `build_verify_cmd`. `claude_code_action_ref` is a schema-required mirror, not read at run time.

One-command onboarding installs the runner's hooks (Lefthook by default), the in-session
`.claude` bundle, and the caller workflows. Run it from the consumer repository's root;
`$PLATFORM` is the platform clone:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier standard --enable-fix-loop
# PowerShell twin: scripts/setup-scan-fix.ps1 in the platform clone
```

## Cloud Provider Auto-Detection

When `--cloud-provider` is not specified, scan.py auto-detects the provider by:
1. Checking `.scanning/configs/` for provider-specific files
2. Scanning Terraform provider blocks in `.tf` files

This is intentional for local/agent use. In CI (reusable-scan.yml), the cloud provider is always required explicitly for deterministic behavior.

## Integration with Pre-Commit Hooks

scan.py and pre-commit hooks share the same `.scanning/last-scan.json` output path. The last writer wins. This means:

- After a `git commit`, `.scanning/last-scan.json` contains results from the last pre-commit hook that ran
- After running `python scripts/scan.py`, it contains scan.py results

Agents should run scan.py directly rather than relying on hook output for comprehensive results.

## Suppression and Baseline Filtering

By default, scan.py applies both suppression and baseline filtering:

- **Suppressions**: Findings matching entries in `.scan-suppressions.yaml` are left out of the report and the total count
- **Baselines**: Findings matching entries in `.scan-baseline/baseline.json` are left out of the report and the total count

Use `--skip-suppressions` and `--skip-baseline` to include them. scan.py reports only CRITICAL and HIGH by default; add `--severity CRITICAL,HIGH,MEDIUM,LOW` to see every finding.
