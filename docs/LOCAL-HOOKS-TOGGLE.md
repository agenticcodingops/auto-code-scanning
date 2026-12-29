# Pause the local checks

You can pause the checks on your computer without removing anything. The scan on GitHub and the fix loop still run. Do this when
unfinished work must be committed or pushed and the hooks block it.

## 1. Turn the checks off

In `scan-config.yaml`, set:

```yaml
global:
  local_hooks_enabled: false   # default true; pauses scanners, not config validation
```

With Lefthook, at the next commit, each scanner prints `local scanning disabled (scan-config.yaml: local_hooks_enabled: false)` and does not run.

A push reads this value from the commit that you push. So commit the change first: a change that is only on your disk does not
pause the push checks.

The check of `scan-config.yaml` itself still runs if you use Lefthook. The files for pre-commit do not have that check.

**With pre-commit, this setting pauses only the push checks of this platform.** Its commit hooks still run and can still block, because they read the settings
file in pre-commit's own copy of the platform, not yours. Hooks from other repositories, such as `terraform_validate`,
`check-yaml` and `detect-private-key`, also still run. To skip a commit hook, use
[`SKIP`](DEVELOPER-WORKFLOW.md#if-you-must-skip-a-check).

## 2. Turn the checks on again

Set the value to `true`, or delete the line. Only the exact value `false` turns the checks off. If the line is missing, they run.

The setting can also stand at the top level of the file, outside `global`. If your file has it in both places, change or delete both:
one `false` that is left can keep the checks off.

## Other ways to skip a check

These do not change `scan-config.yaml`:

| For | Off | On |
|---|---|---|
| One command, with Lefthook | `LEFTHOOK=0 git commit -m "message"` | Nothing to do |
| One terminal, with Lefthook | `export LEFTHOOK=0` | `unset LEFTHOOK` |
| Only you, with Lefthook | Add a `lefthook-local.yml` that Git ignores, with `pre-commit: {skip: true}` and `pre-push: {skip: true}` | Delete the file |
| This copy of the repository, with Lefthook | `lefthook uninstall` | `lefthook install` |

To skip one hook, or if you use pre-commit, see [If you must skip a check](DEVELOPER-WORKFLOW.md#if-you-must-skip-a-check).

## What this does not pause

- The scan on GitHub. It has its own workflow files. To stop it, turn off the workflow or change when it starts.
- The fix loop. To pause it, set `fix_loop.enabled: false` on the base branch. If you only remove the label `ai-autofix`, a review
  no longer starts it, but a start by hand still works, because that needs no label.
- The hooks of Claude Code in `.claude/hooks/`. They are not Git hooks. `CC_SKIP_SECRET_HOOK=1` and `CC_SKIP_SEMGREP_HOOK=1` skip the
  checks of each file. `CC_STOP_SCAN_TYPE` only selects the scan at the end of an answer. To turn that one off, remove the hook from
  `.claude/settings.json`.

## Next step

[Work with the checks every day](DEVELOPER-WORKFLOW.md).
