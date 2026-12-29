# Check edits in Claude Code

These hooks scan each file that Claude Code edits. If they find a problem, Claude Code sees it in the same session and can correct it
before you commit.

You need Claude Code, and a repository where set-up has run: see
[Scan on your own computer](../../docs/QUICK-START-5MIN.md). The hooks use Trivy, and Semgrep for C#, TypeScript and
JavaScript. If a tool is not installed, its scan is skipped.

The hooks are an early check. They do not replace the checks when you commit, when you push and on the pull request.

## What set-up adds

```text
.claude/
  settings.json              which hooks run, and when
  hooks/
    posttooluse-scan.ps1     scans one file after each edit
    posttooluse-scan.sh      the same, for Bash
    stop-scan.ps1            scans once before Claude Code finishes
    stop-scan.sh             the same, for Bash
```

On Windows, `settings.json` uses `pwsh` (PowerShell 7). On macOS and Linux, set-up installs `settings.unix.json` under this name, which
uses `bash`.

The hooks call the shared scripts in `scripts/` and `hooks/`. Commit all these files to your repository. `.claude/` is in the shipped list
`fix_loop.gated_paths`. While it is there, the [fix loop](../../docs/FIX-LOOP.md) cannot change these files: a check refuses the whole fix.

## 1. Check your settings file

If you already had a `.claude/settings.json`, set-up left it as it was, and the hooks do not run yet. Open
[settings.json](settings.json) for Windows, or [settings.unix.json](settings.unix.json) for macOS and Linux, and copy its entries under `hooks` into your file.

Check that the commands use a shell that you have. For Bash, a command looks like this:

```json
"command": "bash .claude/hooks/posttooluse-scan.sh"
```

## 2. Check that it works

Start a new Claude Code session in your repository, and ask it to write this file as `src/hook-check.js`:

```javascript
function run(req, res) {
  eval(req.query.code);
}
module.exports = run;
```

The hook reports findings of Semgrep, and Claude Code sees them. Delete the file afterwards.

You can also run the hook yourself. Create the file, and then use Bash:

```bash
echo '{"tool_input":{"file_path":"src/hook-check.js"}}' | bash .claude/hooks/posttooluse-scan.sh
echo $?
```

It prints the findings, and the last line is `2`. If you see `0`, a tool is missing or one of the `CC_SKIP_` settings is on.

## What each hook does
<a id="how-it-works"></a>

After each edit (`PostToolUse`, for `Write`, `Edit` and `MultiEdit`), the first hook scans only the edited file. It looks for CRITICAL and HIGH
secrets with Trivy, and runs Semgrep with `p/csharp` on `.cs` files and `p/typescript` on `.ts`, `.tsx`, `.js` and `.jsx` files. For a secret, it gives the rule and the place, not
the value. The built-in rules of Trivy skip Markdown files and files with a test name, such as `a.test.ts` or `test_a.py`, so a secret
there is not reported. The second hook also skips folders such as `tests/` and `examples/`.

Before Claude Code finishes (`Stop`), the second hook runs `scripts/scan-and-fix` over your working files. By default it looks for
secrets. If it finds something, it writes `.claude/scan-findings.json` and Claude Code continues to work. It stops Claude Code at most once, so there
is no endless loop.

| Hook | Exit code 2 | Exit code 0 |
|---|---|---|
| After each edit | There are findings, or the scan failed. Claude Code sees the text | Nothing was found, the tool is not installed, or a setting skips the scan |
| Before Claude Code finishes | There are findings, or the scan failed. Claude Code continues | Nothing was found, the hook already stopped it once, or `scan-and-fix` is missing |

## Settings

Set these as environment variables before you start Claude Code:

| Variable | What it does |
|---|---|
| `CC_SKIP_SEMGREP_HOOK=1` | Skips Semgrep after an edit |
| `CC_SKIP_SECRET_HOOK=1` | Skips the secret scan after an edit |
| `CC_STOP_SCAN_TYPE` | What the last scan looks for: `secrets` (the default), `semgrep`, `terraform` or `all` |
| `SEMGREP_RULESET_CSHARP`, `SEMGREP_RULESET_TYPESCRIPT` | Your own Semgrep rules |

They change only the hooks for Claude Code. The `SEMGREP_RULESET_` settings also change the local Semgrep hooks.

On Windows, `CC_STOP_SCAN_TYPE=all` and `scan-and-fix.ps1 -ScanType all` also check C#, but only if
`languages.csharp.enabled` is `true` in `scan-config.yaml`, or if there is a `.sln`, `.slnx` or `.csproj` file. They do not look in `.git`,
`bin`, `obj` and `node_modules`. With `languages.csharp.enabled: false`, they always skip C#. When they check C#, the scan fails if the
solution or `dotnet` is missing, or if the build cannot start or fails.

## Next step

[Use the checks with a coding agent](../../docs/AI-AGENT-GUIDE.md) shows how any agent can run a complete scan and read the
result.
