# Turning local scanning on/off

Local pre-commit / pre-push scanning (the lefthook hooks that run `hooks/dispatcher.sh`)
is **independent of CI**. You can pause it without uninstalling anything and without
affecting the reusable CI workflows or the fix-loop.

## The config switch (recommended)

`scan-config.yaml`:

```yaml
global:
  local_hooks_enabled: false   # default true; pauses scanners, not config validation
```

`hooks/dispatcher.sh` skips pre-commit scanners when this is `false`. Pre-push
scanners read the switch from each pushed object, so an unstaged edit cannot
substitute for committed policy. Where the `validate-scan-config` hook is installed (Lefthook
has it, the pre-commit tier templates do not), it runs even when the switch is false. CI scanning
(`code-security-scan.yml` / `reusable-scan.yml`) and the agentic fix-loop are **not**
affected. Flip it back to `true` (or remove the line) to re-enable. Only an explicit
`false` disables — a missing key keeps scanning on.

Use this when in-progress work needs to commit/push without the hooks blocking it.

## Other quick toggles (no config change)

| Scope | Off | On |
|---|---|---|
| One command | `LEFTHOOK=0 git commit …` | (default) |
| Whole shell session | `export LEFTHOOK=0` | `unset LEFTHOOK` |
| Per-developer, file-based | add a gitignored `lefthook-local.yml` with `pre-commit: {skip: true}` and `pre-push: {skip: true}` | delete it |
| Remove the git-hook shims | `lefthook uninstall` | `lefthook install` |

## What is NOT covered by this switch

- **CI scanning** — separate workflows; disable by toggling the workflow or its triggers.
- **The fix-loop** — set `fix_loop.enabled: false` on the base branch to pause it. Removing the
  `ai-autofix` label stops runs started by reviews, but a manual dispatch needs no label.
- **Claude Code in-session hooks** (`.claude/hooks/*`) — session-only, not git hooks;
  skip the per-file checks with `CC_SKIP_SECRET_HOOK=1` / `CC_SKIP_SEMGREP_HOOK=1`. `CC_STOP_SCAN_TYPE` selects which
  scan the Stop hook runs and does not turn it off; to do that, remove the hook from `.claude/settings.json`.
