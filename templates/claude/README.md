# Claude Code in-session bundle (`templates/claude/`)

This is the **friction-free core** of the platform: a thin, per-repo Claude Code
layer that scans the agent's edits *inside the session* and self-corrects before
anything is committed.

`setup-scan-fix` copies these into a consumer repo as:

```
.claude/
├── settings.json              # wires PostToolUse + Stop hooks
└── hooks/
    ├── posttooluse-scan.ps1   # per-file scan after each Write/Edit (exit 2 -> self-correct)
    ├── posttooluse-scan.sh    # bash twin
    ├── stop-scan.ps1          # final gate before "done" (guarded by stop_hook_active)
    └── stop-scan.sh           # bash twin
```

## How it works

| Hook | Fires | What it does | Exit code |
|------|-------|--------------|-----------|
| **PostToolUse** | after `Write\|Edit\|MultiEdit` | scans ONLY the edited file by language (`p/csharp`, `p/typescript`) + a secret check | `2` = surface findings (or a failed scan) to Claude for in-session fixing; `0` = nothing found, or the scan was skipped because its tool is not installed or a skip variable is set |
| **Stop** | when Claude tries to finish | runs the shared `scan-and-fix` (default `secrets`) as a final gate; guarded by `stop_hook_active` so it blocks at most once | `2` = block "done", list findings; `0` = allow |

**Heavy logic stays in versioned shared scripts** (`scripts/scan-and-fix.{ps1,sh}` +
`hooks/`); these copied files are deliberately thin so a consumer can read them at a glance.

## Cross-platform

Setup installs the variant for your system as `.claude/settings.json`: `settings.json`
(uses `pwsh`, PowerShell 7) on Windows, and `settings.unix.json` (uses `bash`) on macOS and
Linux. It leaves an existing `.claude/settings.json` unchanged. If you kept your own file or
copied the bundle by hand, check that its commands use a shell you have, e.g.:

```json
"command": "bash .claude/hooks/posttooluse-scan.sh"
```

## Escape hatches (for noisy local environments)

- `CC_SKIP_SEMGREP_HOOK=1` — skip the per-file Semgrep scan
- `CC_SKIP_SECRET_HOOK=1` — skip the per-file secret scan
- `CC_STOP_SCAN_TYPE=secrets|semgrep|terraform|all` — choose the Stop gate scan (default `secrets`)
- `SEMGREP_RULESET_CSHARP` / `SEMGREP_RULESET_TYPESCRIPT` — override the ruleset (custom rules)

On Windows, `CC_STOP_SCAN_TYPE=all` and `scan-and-fix.ps1 -ScanType all` skip C#
unless `languages.csharp.enabled: true` is set in `scan-config.yaml` or the working
tree contains a `.sln`, `.slnx` or `.csproj` file. Detection excludes `.git`, `bin`,
`obj` and `node_modules`. Explicit `languages.csharp.enabled: false` always skips
C#, even with project files present. When C# is in use, a missing solution or
`dotnet`, a build that cannot start, or a failed build makes the scan fail.

> Keep `.claude/settings.json` and `.claude/hooks/` in the **consumer** repo. They are
> in `fix_loop.gated_paths`, so the autonomous fix-loop can never modify them.
