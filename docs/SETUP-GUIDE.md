# Complete set-up

This is the long version of [Scan on your own computer](QUICK-START-5MIN.md). Use it when you want
PowerShell commands, pre-commit in place of Lefthook, another tier, or a reason for each step. You need only one of the
two guides.

At the end, checks run when you commit and when you push, and GitHub scans each pull request. If you want only the
pull request check, with nothing installed on your computer, use
[Add one file](../README.md#start-here-add-one-file).

You need a Git repository on GitHub, permission to install programs, and permission to open pull requests. An
administrator of the repository must do step 10.

A **hook** is a program that Git runs before a commit or a push.

| Step | Result |
|---|---|
| [1. Choose a tier, a runner and your languages](#1-choose-a-tier-a-runner-and-your-languages) | You know which options to give set-up |
| [2. Install the tools](#2-install-the-tools) | The tools are on your computer |
| [3. Get the release and the scanners](#3-get-the-release-and-the-scanners) | A copy of the platform at a fixed commit, and three scanners |
| [4. Add the settings files outside your repository](#4-add-the-settings-files-outside-your-repository) | The hooks can find their tools and settings |
| [5. Commit your work, then run set-up](#5-commit-your-work-then-run-set-up) | `=== SETUP COMPLETE ===`, and hooks in your repository |
| [6. Track the policy files](#6-track-the-policy-files) | Git keeps the settings and ignores the reports |
| [7. Check the set-up](#7-check-the-set-up) | A clean result from the verifier |
| [8. Open the first pull request, with the settings](#8-open-the-first-pull-request-with-the-settings) | A commit that the hooks scanned |
| [9. Open the second pull request, with the workflow files](#9-open-the-second-pull-request-with-the-workflow-files) | The first scan on GitHub |
| [10. Make the checks required](#10-make-the-checks-required) | A failed check stops a merge |

The commands install release `v3.1.7`, the current one. Always use a release tag or a commit SHA, never `@main`. <!-- x-release-please-version -->

## 1. Choose a tier, a runner and your languages

### Tier

A **tier** is a starting set of settings. Choose `standard`, unless your
team needs a smaller first set or stricter rules.

| Tier | `fix_loop.enabled` | Terraform template for pre-commit |
|---|---|---|
| starter | false | Secrets with Trivy, private-key detection, basic file checks, Terraform formatting |
| standard | false | Adds Gitleaks, Trivy for Terraform, Terraform validation, and TFLint at push |
| strict | true | Adds the full Terraform scan at push, strict Checkov, the check of the exceptions file and terraform-docs |

[Move to a stricter tier](TIER-UPGRADE-GUIDE.md) lists the exact differences.

### Runner

The runner is the program that starts the hooks. Lefthook is the default. It installs the same hooks for every
tier: secret checks, hooks for the languages and formatters of the files that you stage, and Checkov, TFLint and a .NET build at
push. The tier does not change that list or any limit. Each hook has its own limit: for example,
`trivy-iac-critical` blocks only CRITICAL findings.

With pre-commit, the tier decides the hooks. The templates are for Terraform. To add hooks for application code, use
[Local checks, one by one](HOOK-REFERENCE.md).

The list of hooks and `scan-config.yaml` are separate. If you change `enabled` for a language, the
hooks that are installed stay the same.

### Languages

- For Terraform, choose `--languages terraform --cloud-provider aws` (or `azure`, or `gcp`). Without `--cloud-provider`,
  set-up copies the settings for AWS.
- For application code, choose `--languages csharp,typescript`, or one of them.
- For both, name all three languages.
- For SQL, you can also name `sql`, but it does not turn a check on or off. With Lefthook, SQLFluff checks every `.sql` file that
  you stage, in every repository. If you commit SQL, install SQLFluff, or the commit is blocked.

On GitHub, application code gets Semgrep for C# and TypeScript, and a separate secret scan. The formatters and SQLFluff run
only on your computer.

## 2. Install the tools

[Tools to install first](PREREQUISITES.md) says which of these tools your repository needs, and how to install them on
[Windows, macOS and Linux](PREREQUISITES.md#by-operating-system).

Install every tool outside your repository, and Python environments too. The hooks refuse a tool inside the
repository, or a link into it, even with `SCAN_ALLOW_TOOL_ERRORS=1`.

### Tool versions

These are the lowest supported versions. Not every combination has been
tested. The release lock (`scripts/scanner-downloads.json`) names the exact version that
the installer downloads. The versions that the scans on GitHub use are in
[Choose and pin a version](VERSION-PINNING.md#scanner-versions-in-the-terraform-scan).

| Tool | Supported version |
|---|---|
| Bash | 4.4+ |
| Python | 3.11+ with PyYAML and jsonschema |
| PowerShell (`pwsh`) | 7+ |
| Git | 2.0+ |
| Trivy | 0.48.0+; release lock selects 0.76.2 |
| Checkov | 3.0.0+ |
| TFLint | 0.50.0+; release lock selects 0.66.0 |
| Gitleaks | 8+, and at least 8.19; release lock selects 8.30.1 |
| Lefthook **or** pre-commit | 1.6+ **or** 3.2.0+ |
| Terraform | Match your project's `required_version` |
| terraform-docs | 0.12.0+ |
| Node.js / npm | Supported long-term support (LTS) release |
| Semgrep | 1.60+; the commands below install the version that CI uses |
| .NET SDK | 8+ or your project's required SDK |
| ESLint | 9+ |
| Prettier | The commands below install 3.6.2 |
| SQLFluff | 3+ |
| GitHub CLI (`gh`) | Current supported release |

On every system, check `bash --version`, `python --version`, `pwsh --version`,
`git --version` and, for Terraform, `terraform --version`. On macOS, put Homebrew's Bash
first on `PATH` in your shell start-up file, because the system `/bin/bash` is too old. If `python3` is your
Python 3.11+ command, use it in place of `python` below.

The pre-commit templates use pre-commit-hooks v6.0.0 and pre-commit-terraform
v1.110.0. They also need `terraform-docs`: install it from your package manager, and check
`terraform-docs --version` before you stage Terraform files. Lefthook does not need it, in any tier.

### Python environments

Install PyYAML, jsonschema and Checkov in an environment outside your repository, and keep it
active for the next steps. PowerShell:

```powershell
python -m venv "$HOME/.venvs/auto-code-scanning"
& "$HOME/.venvs/auto-code-scanning/Scripts/Activate.ps1"
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

macOS or Linux:

```bash
python3 -m venv "$HOME/.venvs/auto-code-scanning"
. "$HOME/.venvs/auto-code-scanning/bin/activate"
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

Install Lefthook from your package manager. If you choose pre-commit, put it in a second
environment: one of its parts can need a newer `packaging` package than Checkov accepts. PowerShell:

```powershell
python -m venv "$HOME/.venvs/acs-pre-commit"
& "$HOME/.venvs/acs-pre-commit/Scripts/python.exe" -m pip install pre-commit==4.7.0
$env:PATH = "$HOME/.venvs/auto-code-scanning/Scripts;$HOME/.venvs/acs-pre-commit/Scripts;$env:PATH"
pre-commit --version
```

macOS or Linux:

```bash
python -m venv "$HOME/.venvs/acs-pre-commit"
"$HOME/.venvs/acs-pre-commit/bin/python" -m pip install pre-commit==4.7.0
export PATH="$HOME/.venvs/auto-code-scanning/bin:$HOME/.venvs/acs-pre-commit/bin:$PATH"
pre-commit --version
```

If you use other paths, keep the Python of the scanner environment first on `PATH`.

For C#, TypeScript or JavaScript, install Semgrep, also in an environment of its own. It
needs a different `jsonschema` version from the scanner environment. Put it at the end of
`PATH`. PowerShell:

```powershell
python -m venv "$HOME/.venvs/acs-semgrep"
& "$HOME/.venvs/acs-semgrep/Scripts/python.exe" -m pip install semgrep==1.184.0
$env:PATH = "$env:PATH;$HOME/.venvs/acs-semgrep/Scripts"
semgrep --version
```

macOS or Linux:

```bash
python -m venv "$HOME/.venvs/acs-semgrep"
"$HOME/.venvs/acs-semgrep/bin/python" -m pip install semgrep==1.184.0
export PATH="$PATH:$HOME/.venvs/acs-semgrep/bin"
semgrep --version
```

For C#, also install the .NET SDK that your project uses.

## 3. Get the release and the scanners

Work in a folder outside your repository. The commands download the platform, find the full commit SHA of the newest
release, and install Trivy, TFLint and Gitleaks. The installer compares each download with a SHA-256 value in the release
before it opens the archive. Do not use another download script in its place.

Read the [changelog](../CHANGELOG.md) before you choose a release. The commands take the newest one from `version.txt`. For
another release, change the line that sets `$Release` or `RELEASE`, and write the version there without the `v`. A value that you
set before the commands is overwritten. PowerShell:

```powershell
$Platform = Join-Path $HOME 'tools/auto-code-scanning'
git -c core.autocrlf=false clone https://github.com/agenticcodingops/auto-code-scanning.git $Platform
$Release = (Get-Content "$Platform/version.txt").Trim()
git -C $Platform fetch origin --tags
$ScanSha = (git -C $Platform rev-parse "refs/tags/v${Release}^{commit}").Trim()
git -C $Platform checkout --detach $ScanSha
$ScanSha
python "$Platform/scripts/install-scanner.py" trivy
python "$Platform/scripts/install-scanner.py" tflint
python "$Platform/scripts/install-scanner.py" gitleaks
$env:PATH = "$HOME/.local-scanning-tools/bin;$env:PATH"
```

macOS or Linux:

```bash
PLATFORM="$HOME/tools/auto-code-scanning"
git -c core.autocrlf=false clone https://github.com/agenticcodingops/auto-code-scanning.git "$PLATFORM"
RELEASE="$(cat "$PLATFORM/version.txt" | tr -d '\r\n')"
git -C "$PLATFORM" fetch origin --tags
SCAN_SHA="$(git -C "$PLATFORM" rev-parse "refs/tags/v${RELEASE}^{commit}")"
git -C "$PLATFORM" checkout --detach "$SCAN_SHA"
printf '%s\n' "$SCAN_SHA"
python "$PLATFORM/scripts/install-scanner.py" trivy
python "$PLATFORM/scripts/install-scanner.py" tflint
python "$PLATFORM/scripts/install-scanner.py" gitleaks
export PATH="$HOME/.local-scanning-tools/bin:$PATH"
```

- Write down the SHA that the commands print. You need it in step 9.
- Keep this folder, in a place that the system does not clean. Step 7 and later upgrades use it.
- If the folder exists already, use a clean copy or another path.
- `$Platform`, `PLATFORM` and the change to `PATH` last only for this terminal. Set them again in a new one.
- On Windows, the installer supports x64 (AMD64) only: `scanner-downloads.json` has no `windows-arm64` entries. An
  installation on Windows ARM64 has not been tested.

## 4. Add the settings files outside your repository

TFLint, Prettier and ESLint read only settings that you keep outside the
repository, so that a pull request cannot change what they do. Do the parts that fit your code.

### TFLint, for Terraform

Read the settings for your cloud first, with the sources and versions of the plug-ins. The file must have no
`plugin_dir` setting. For Azure or Google Cloud, replace `aws` in every path. PowerShell:

```powershell
$Trusted = Join-Path $HOME '.config/auto-code-scanning/aws'
New-Item -ItemType Directory -Force $Trusted | Out-Null
Copy-Item "$Platform/configs/aws/.tflint.hcl" "$Trusted/tflint.hcl"
$env:SCAN_TFLINT_CONFIG = "$Trusted/tflint.hcl"
$env:SCAN_TFLINT_PLUGIN_DIR = "$Trusted/plugins"
```

macOS or Linux:

```bash
TRUSTED="$HOME/.config/auto-code-scanning/aws"
mkdir -p "$TRUSTED"
cp "$PLATFORM/configs/aws/.tflint.hcl" "$TRUSTED/tflint.hcl"
export SCAN_TFLINT_CONFIG="$TRUSTED/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$TRUSTED/plugins"
```

Keep this file and the plug-in folder where other contributors cannot change them. Your repository also gets a copy of the
TFLint settings, but the hook does not use that copy.

### Prettier, for every repository that uses Lefthook

Lefthook also formats Markdown and JSON, and set-up adds JSON files. So a Terraform-only repository needs
Prettier too. Skip this part only if you use pre-commit and do not add the `prettier` hook to it. PowerShell:

```powershell
$FormatTools = Join-Path $HOME '.config/auto-code-scanning/formatters'
New-Item -ItemType Directory -Force $FormatTools | Out-Null
npm install --prefix $FormatTools prettier@3.6.2
'{}' | Set-Content -Encoding utf8 "$FormatTools/prettier.json"
'**/schemas/**' | Set-Content -Encoding utf8 "$FormatTools/.prettierignore"
$env:SCAN_PRETTIER_BIN = "$FormatTools/node_modules/.bin/prettier.cmd"
$env:SCAN_PRETTIER_CONFIG = "$FormatTools/prettier.json"
```

macOS or Linux:

```bash
FORMAT_TOOLS="$HOME/.config/auto-code-scanning/formatters"
mkdir -p "$FORMAT_TOOLS"
npm install --prefix "$FORMAT_TOOLS" prettier@3.6.2
printf '{}\n' > "$FORMAT_TOOLS/prettier.json"
printf '**/schemas/**\n' > "$FORMAT_TOOLS/.prettierignore"
export SCAN_PRETTIER_BIN="$FORMAT_TOOLS/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$FORMAT_TOOLS/prettier.json"
```

The ignore file keeps the copied `schemas/` exactly as they are in the release. If you already have an ignore file there, add the
rule to it. Prettier runs from this outside folder, so a `.prettierignore` in your repository does not protect
those files.

### ESLint, for TypeScript or JavaScript

This file starts with the recommended rules. Add
your team's reviewed rules and plug-ins to it. PowerShell:

```powershell
$LintTools = Join-Path $HOME '.config/auto-code-scanning/eslint'
New-Item -ItemType Directory -Force $LintTools | Out-Null
npm install --prefix $LintTools eslint@10 typescript@5 typescript-eslint@8
@'
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { files: ['**/*.{js,jsx,cjs,mjs,ts,tsx}'] },  // without this, ESLint skips .jsx files
  tseslint.configs.recommended,
);
'@ | Set-Content -Encoding utf8 "$LintTools/eslint.config.mjs"
$env:SCAN_ESLINT_BIN = "$LintTools/node_modules/.bin/eslint.cmd"
$env:SCAN_ESLINT_CONFIG = "$LintTools/eslint.config.mjs"
```

macOS or Linux:

```bash
LINT_TOOLS="$HOME/.config/auto-code-scanning/eslint"
mkdir -p "$LINT_TOOLS"
npm install --prefix "$LINT_TOOLS" eslint@10 typescript@5 typescript-eslint@8
cat > "$LINT_TOOLS/eslint.config.mjs" <<'CONFIG'
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { files: ['**/*.{js,jsx,cjs,mjs,ts,tsx}'] },  // without this, ESLint skips .jsx files
  tseslint.configs.recommended,
);
CONFIG
export SCAN_ESLINT_BIN="$LINT_TOOLS/node_modules/.bin/eslint"
export SCAN_ESLINT_CONFIG="$LINT_TOOLS/eslint.config.mjs"
```

[Scan application code](APP-CODE-SCANNING.md#3-set-up-eslint-and-prettier) says what to do when the
rules must come from your repository. The .NET build and
format hooks run code of the project: use them only for repositories that you trust.

On Windows, `SCAN_PRETTIER_BIN` and `SCAN_ESLINT_BIN` must end in `.cmd`, also in Git Bash.
Without it, the hook stops with an error from version 3.2.0. In version 3.1.7 and earlier it
reports `PASS` without checking the file, so an ESLint error does not block the commit.

### Keep the settings for new terminals, IDEs and Git clients

The changes to `PATH` and the `SCAN_*` variables last only for the terminal where you set them.
A hook that cannot find them ends with exit code 1. So a commit from a new terminal, an IDE or a
Git client with windows is blocked, with an error such as `Set SCAN_PRETTIER_BIN and
SCAN_PRETTIER_CONFIG to external trusted paths` or `SCAN_TFLINT_CONFIG must name a
trusted external config`. Save them for your user account, with the paths that you
created. Leave out the Prettier lines if you use pre-commit without the `prettier` hook, and add the
ESLint lines if you set those variables.

On Windows, use the same PowerShell 7 terminal where you set the variables, because
`$env:...` still holds the values. This writes user variables and needs no
administrator rights:

```powershell
$UserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$Add = "$HOME\.venvs\auto-code-scanning\Scripts;$HOME\.local-scanning-tools\bin"
# With pre-commit, also add its environment:
# $Add += ";$HOME\.venvs\acs-pre-commit\Scripts"
# With Semgrep, also add its environment:
# $Add += ";$HOME\.venvs\acs-semgrep\Scripts"
[Environment]::SetEnvironmentVariable('Path', "$Add;$UserPath", 'User')
foreach ($Name in 'SCAN_TFLINT_CONFIG', 'SCAN_TFLINT_PLUGIN_DIR',
                  'SCAN_PRETTIER_BIN', 'SCAN_PRETTIER_CONFIG') {
    [Environment]::SetEnvironmentVariable($Name, [Environment]::GetEnvironmentVariable($Name), 'User')
}
# TypeScript: repeat the loop with 'SCAN_ESLINT_BIN', 'SCAN_ESLINT_CONFIG'.
```

`setx NAME "value"` also sets a user variable, but do not use it for `Path`: `setx`
cuts values longer than 1,024 characters. Windows puts the system `PATH` before the
user `PATH`. If `Get-Command python` in a new terminal shows a system-wide Python
in place of the scanner environment, install `PyYAML==6.0.3 jsonschema==4.26.0` into
that Python too, because the hooks use the first `python` that they find.

On macOS, the default shell is zsh. Add this to `~/.zprofile`. Replace `aws` with
your cloud. On an Intel Mac, Homebrew is `/usr/local/bin/brew`:

```bash
cat >> ~/.zprofile <<'PROFILE'
export PATH="$(/opt/homebrew/bin/brew --prefix bash)/bin:$PATH"
export PATH="$HOME/.venvs/auto-code-scanning/bin:$HOME/.local-scanning-tools/bin:$PATH"
# With pre-commit: export PATH="$PATH:$HOME/.venvs/acs-pre-commit/bin"
# With Semgrep: export PATH="$PATH:$HOME/.venvs/acs-semgrep/bin"
export SCAN_TFLINT_CONFIG="$HOME/.config/auto-code-scanning/aws/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$HOME/.config/auto-code-scanning/aws/plugins"
export SCAN_PRETTIER_BIN="$HOME/.config/auto-code-scanning/formatters/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$HOME/.config/auto-code-scanning/formatters/prettier.json"
PROFILE
```

On Linux with Bash, add the same lines to `~/.profile`, without the Homebrew line.
A terminal in a desktop session that is already open does not read `~/.profile` until you
log out and in again. Until then, run `. ~/.profile` in it:

```bash
cat >> ~/.profile <<'PROFILE'
export PATH="$HOME/.venvs/auto-code-scanning/bin:$HOME/.local-scanning-tools/bin:$PATH"
# With pre-commit: export PATH="$PATH:$HOME/.venvs/acs-pre-commit/bin"
# With Semgrep: export PATH="$PATH:$HOME/.venvs/acs-semgrep/bin"
export SCAN_TFLINT_CONFIG="$HOME/.config/auto-code-scanning/aws/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$HOME/.config/auto-code-scanning/aws/plugins"
export SCAN_PRETTIER_BIN="$HOME/.config/auto-code-scanning/formatters/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$HOME/.config/auto-code-scanning/formatters/prettier.json"
PROFILE
```

Then open a new terminal, and check `python --version`, `trivy --version` and
`echo $SCAN_TFLINT_CONFIG` (in PowerShell, `$env:SCAN_TFLINT_CONFIG`).

Restart your IDE and your Git client too. They read these variables only when they
start:

- On Windows, close every window of the program and start it again.
- On Linux, log out and in again: most desktop sessions read `~/.profile` only then.
- On macOS, a program that you start from the Dock or Finder does not read `~/.zprofile`. Start it
  from a terminal (for example `code .`), or set the variables in its own settings.

## 5. Commit your work, then run set-up

Set-up copies the hooks, schemas, shared scripts, scanner settings, workflow files and
optional Claude Code hooks (`.claude/`) into your repository, and installs the Git hooks.

1. Go to the root of your repository. It must already be a Git repository.
2. Commit your work, or save copies of the files that set-up replaces. It replaces these
   without asking, on every run, and your uncommitted edits too:
   - `lefthook.yml`, `hooks/`, `schemas/` and the shared files in `scripts/`
   - `.scanning/configs/`
   - `.github/workflows/code-security-scan.yml` and, for Terraform, `.github/workflows/terraform-scan.yml`
   - with `--enable-fix-loop`, also `.github/workflows/autonomous-fix.yml`, with your list of the people and apps who can start the fix loop
   - the four files that it puts in `.claude/hooks/`

   If you already have Git hooks of your own in `.git/hooks/`, copy them to another place too, because a commit does not save them. Lefthook renames
   its `pre-commit` and `pre-push` files to `.old`, and they no longer run. If Git uses another folder for hooks (`core.hooksPath`), copy the
   hooks in that folder too: Lefthook 2.1 and later refuses to install, and earlier versions rename the hooks there. With pre-commit, set-up reports an error if there is a `pre-push` hook of your own.

   If you followed [Add one file](../README.md#start-here-add-one-file), one of those two workflow files is yours. Set-up
   writes its own copy over it: your settings are gone, and a release tag stands in place of your pinned commit. Step 9 puts them back.
3. Run one set-up command. This example is for Terraform on AWS and the standard tier.

   PowerShell:

   ```powershell
   python "$Platform/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard --hooks-runner lefthook
   ```

   macOS or Linux:

   ```bash
   python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard --hooks-runner lefthook
   ```

   For application code, replace the language and cloud options with
   `--languages csharp,typescript`.
4. You see this at the end, with exit code 0:

   ```text
   === SETUP COMPLETE ===
   Next: review scan-config.yaml; review caller workflow commit pins; test a commit.
   ```

   If you see `=== SETUP COMPLETED WITH ERRORS ===` and another exit code, something failed.
   Read the messages above that line, then
   [Fix a scanning problem](TROUBLESHOOTING.md#setup-verification-output). Do not continue before you have corrected it.
5. Compare the replaced files with your copies, and put back your own reviewed settings. Do not change
   the shared code: it must match the release.

### Check the tools that set-up does not check

Set-up looks for Trivy, Python, Git, the runner and, for Terraform, also Terraform, TFLint and
Checkov. It does not look for Semgrep, the .NET SDK, Prettier, ESLint or SQLFluff. If one of them is missing,
the first commit that needs it is blocked. Check the ones that you need, in Bash (in PowerShell, write `& $env:SCAN_ESLINT_BIN`
in place of `"$SCAN_ESLINT_BIN"`):

```bash
semgrep --version              # C#, TypeScript, JavaScript
dotnet --version               # C#
"$SCAN_ESLINT_BIN" --version   # TypeScript, JavaScript
"$SCAN_PRETTIER_BIN" --version # every repository that uses Lefthook
sqlfluff --version             # SQL
```

### Options that you may need

An existing `scan-config.yaml` stays as it is. The language and cloud options shape only a
new file. If you already have one, edit `languages.<name>.enabled` and the `build` settings
yourself. `--force` replaces the whole file, so check first what you would lose.

If your C# or TypeScript code is in a subfolder, set `languages.csharp.build.working_dir` to the folder of the solution, and
`solution` relative to that folder (for example `api` and `App.slnx`). For
TypeScript, set `languages.typescript.build.working_dir`.

The strict template sets `fix_loop.enabled: true`. If you want only the scans, set it to
`false`.

For pre-commit, use `--hooks-runner pre-commit`. Set-up then also installs a script as `.git/hooks/pre-push`, which
`hooks/pre-push.py --install-pre-commit` writes. The script scans everything that Git is about to push,
then passes the same input to pre-commit's own push hook, which it keeps as
`.git/hooks/pre-push.pre-commit`. Do not replace it with a plain
`pre-commit install --hook-type pre-push`.

If you add a language later, merge the change that turns it on before you add code in that language. The scan on
GitHub reads the languages from the branch that you merge into. If your workflow file has a `languages:` line, that line
replaces the choice in `scan-config.yaml`. For C#, add `csharp` there, and for TypeScript or JavaScript, add `typescript`. Do not add
`sql` or `terraform`: the scan fails with any other value.

### Undo set-up before you commit

1. Remove the Git hooks, as in step 2 of [Remove the set-up](consumer-repo-setup-guide.md#uninstall).
2. Put back the files that set-up replaced, from your copies or with `git restore <file>`.
3. Delete the files that set-up added. `git status` also lists new files of your own, so compare
   with the list in step 3 of the same guide.

If you have committed the installation, follow all the steps of that guide.

## 6. Track the policy files

Git must ignore the reports of each run, but keep the scanner settings. Add these lines to your `.gitignore`:

```gitignore
.scan-results/
.scan-baseline/tmp/
__pycache__/
.scanning/*
!.scanning/configs/
```

If an older line ignores all of `.scanning/`,
remove that line, or add `.scanning/configs/.checkov.yaml` with `git add --force`.
The push check needs that file in the commit that you push.

Also track `scan-config.yaml`, `hooks/`, `schemas/`, `scripts/`, the file of your runner, the workflow files, and
the `.claude/` files if you keep them. Never put a token in these files.

The copied shell files need LF line endings. Add these lines to your
`.gitattributes` before you stage files, above all on Windows:

```gitattributes
*.sh text eol=lf
*.py text eol=lf
*.json text eol=lf
*.yaml text eol=lf
*.yml text eol=lf
```

## 7. Check the set-up

Set-up already ran the verifier once. Run it again after you change the settings. Run it from the root of your repository,
but with the script in the platform folder of step 3, because set-up does not copy
everything that it needs. Name your own runner and tier. PowerShell:

```powershell
pwsh -NoProfile -File "$Platform/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier standard
$env:STRICT = '1'; python scripts/validate-scan-config.py
```

macOS or Linux:

```bash
pwsh -NoProfile -File "$PLATFORM/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier standard
STRICT=1 python scripts/validate-scan-config.py
```

The verifier ends with exit code 0 and no failed checks. A warning about a missing `.trivyignore` is allowed.
The PowerShell set-up shows only the first 30 lines of the verifier's output, but it waits for the end and reports the
result. To see every line, run the verifier yourself.

For a repository with only application code, the verifier skips the Terraform tools. It does so only when all three of
these are true:

- `scan-config.yaml` sets `languages.terraform.enabled` to `false`;
- it sets at least one other language to `true`;
- the repository has no `.tf` or `.tf.json` file: not in the index, in `HEAD`, in the tip of a local branch or in a tag, and none
  that is untracked and not ignored.

If the settings file is missing or cannot be read, or the value is not `true` or `false`, Terraform stays in the check. A
settings file that set-up creates without `--languages` turns on no language, so the Terraform checks stay too. The
verifier counts skipped checks separately and gives the reason. The checks for Trivy, Python, Git, the runner and the installed
hooks always run.

Without `-HooksRunner`, the verifier uses the runner that has a settings file. If both or neither have one, it
uses Lefthook. The versions of your local tools come from `PATH`, not from `scan-config.yaml`.

This check proves that the parts are installed, not that every security rule works. It compares the file of your
runner with the shipped template, and the pre-commit versions too. So with pre-commit, run the verifier with the release tag first. Then replace the platform's
`rev:` with the full SHA, review that change, and test it with a real commit. If you change the runner's file in another way,
review it separately.

## 8. Open the first pull request, with the settings

You need two pull requests, because the scan on GitHub reads its settings from the branch that you merge into.
Without the first one, the scan cannot find out your languages, and the secret scan, which depends on that, cannot run.

<p align="center">
  <img src="images/two-pull-requests.svg" width="520" alt="Two pull requests, settings first. Pull request 1 adds the settings: scan-config.yaml, .scanning/configs, hooks, schemas and scripts. Merge it into main. Pull request 2 adds the workflow files in .github/workflows. Its scan reads the settings from main.">
</p>

Stage a real change too, so that the commit scans more than the new files.

For application code only, change a file in one of your languages. Do not create the three files below, because they
would bring the Terraform tools back into the check.

For Terraform, in a new test repository, these small files need no cloud account. Save this as `main.tf`:

```hcl
terraform {
  required_version = ">= 1.0"
}
```

Save this as `variables.tf`:

```hcl
variable "example" {
  type        = string
  description = "A non-secret onboarding value."
  default     = "hello"
}
```

Save this as `outputs.tf`, so that the variable is used:

```hcl
output "example" {
  description = "The non-secret onboarding value."
  value       = var.example
}
```

Then make a branch and commit. `git add` leaves out the workflow files, because they belong in the second pull request:

```bash
git switch -c adopt-scanning
git add -- . ':(exclude).github/workflows'
git diff --cached --name-only
git commit -m "chore: adopt security scanning"
```

The secret checks run, and the commit succeeds. The output looks like this:

```text
[trivy-secrets] Scanning... (12 staged files)
[trivy-secrets] PASS: No findings above threshold
```

- A line with `(skip)` means that the hook did not run. Look for the hook of the
  language that you staged, for example `[semgrep-csharp]`.
- Lefthook, and pre-commit in the standard and strict tiers, also check Terraform security at
  commit. In the starter tier, pre-commit only formats Terraform. Use the command below as well.
- If you use pre-commit and a formatter changed files, read the changes, `git add` them and
  commit again.
- If the commit is blocked, see [Fix a scanning problem](TROUBLESHOOTING.md).
- Hooks that report results write `.scanning/last-scan.json`. They run at the same time and share
  that file, so it holds the result of the last one.

To scan the Terraform files on disk at any time:

```bash
python scripts/scan.py . --tools trivy --format json
```

Exit code 0 means no finding at the chosen level, 1 means findings and 2 means that a tool failed.

At commit, the security scanners read what you staged, not what is on disk. ESLint, SQLFluff and the
formatters read the files on disk. At push, the scanners read the commits that you push.

Push the branch, open the pull request, and merge it.

## 9. Open the second pull request, with the workflow files

Start from the updated `main`. Set-up always writes `code-security-scan.yml`, and also `terraform-scan.yml` when you
choose `terraform`. Keep them as two files, each with its own workflow name. If both jobs are in one
file, the two scans can cancel each other.

1. If you had a workflow file before, run `git diff .github/workflows` to see what set-up changed. Put back your
   `cloud-provider`, your other settings and your pins.

   Does your file for application code have a `languages:` line? Remove it, or name `csharp`, `typescript` or both there. Use
   `typescript` for JavaScript too. No other value works, so do not add `sql` or `terraform`.
   GitHub then follows this line and not `scan-config.yaml`, so it does not scan a language that is missing there.
2. In each file, replace the release tag on the `uses:` line with the full SHA from step 3. In the Terraform file, set
   `scanning-repo-ref` to the same SHA. Set `cloud-provider` to your cloud too: set-up always writes `aws` there, also when you gave it another
   `--cloud-provider`. Change these lines and leave the rest as it is
   ([templates](../templates/workflows/)):

   ```yaml
   # .github/workflows/code-security-scan.yml
       uses: agenticcodingops/auto-code-scanning/.github/workflows/code-security-scan.yml@<full-sha> # v3.1.7 x-release-please-version
   ```

   ```yaml
   # .github/workflows/terraform-scan.yml
       uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<full-sha> # v3.1.7 x-release-please-version
       with:
         terraform-directory: "."
         cloud-provider: "aws"          # aws | azure | gcp
         scanning-repo-ref: "<full-sha>"
   ```

   With pre-commit, also replace the `rev:` tag of the platform with the same SHA.
3. Change the branch names under `on:` to yours. The shipped files scan only pull requests into `main` and `develop`, and pushes to `main`.
   With other names, no scan runs.
4. If your repository is private and has no code scanning, add `upload-sarif: false` under
   `with:` in both files. The scans still run, and still pass or fail.
5. Commit the workflow files, push and open the pull request. Its checks are your first scan with these settings.

### Results in code scanning

The scans can send their results to GitHub code scanning, as SARIF reports (a standard file format for scan
results). A public repository has code scanning. For a private repository, check that it is available and turned on.

An upload can fail although the scan passes. In the Terraform workflow, the separate Upload SARIF
job fails by default. If a missing upload must stop a merge, make that check required and keep
`allow-sarif-upload-errors: false`. In the application
workflow, a failed upload does not fail the job, so read its log. In both, a missing report can
skip one upload, so check that all the expected categories are there.

`fail-on-findings: false` relaxes only the limit on findings. An unfinished scan still fails.

### Permissions

Every workflow file with a `permissions:` block, and every shared workflow between yours and ours,
needs `contents: read`, `actions: read` and `security-events: write`. Keep them also
when uploads are off: the jobs ask for them in every case. The Terraform
file also needs `pull-requests: write`, for the comment. No job in
the application workflow uses that permission today, although the shipped file asks for it. In a private repository, the
upload reads details of the workflow run, and needs `actions: read` for that. The scans need no repository secret.

### Notes on the workflow files

- A repository with only Terraform can keep the application file for its separate secret
  scan. Do not turn off `run-secret-scan` to solve an upload problem.
- Call `agenticcodingops/auto-code-scanning` directly, as above. You do not need your
  own copy. If you do call a fork or mirror, also set `scanning-repository` in the Terraform
  file, or the scan still downloads its settings and scripts from this repository:
  see [Use a fork or a mirror](VERSION-PINNING.md#calling-a-fork-or-mirror).
- The fix loop is a separate step for later: see [Let an agent propose a fix](FIX-LOOP.md).

## 10. Make the checks required

After the checks have passed once, an administrator makes them required:
see [Protect your main branch](consumer-repo-setup-guide.md#branch-protection). Until then, a failed check
does not stop a merge.

Each check has the name `<job in your file> / <job name>`, for example `code-scan / Detect languages` or
`terraform-scan / Aggregate Results`. GitHub compares these names. If
you rename the job (`code-scan`, `terraform-scan`), change the required checks
too.

## Exceptions and old findings

You do not need this for a new set-up without findings. Correct a finding first, if you can.
[Handle a false positive](FALSE-POSITIVES.md) shows how to accept one finding.

If you already have many findings, create a **baseline**. It records the findings that you have reviewed, so
that only new ones block. A baseline does not approve an unfinished scan. Exceptions and the baseline apply to the Terraform
scan on GitHub and to `scripts/scan.py`. The local hooks do not use them.

List the present findings, without exceptions:

```bash
python scripts/scan.py . --skip-baseline --skip-suppressions --format json
```

This lists only the CRITICAL and HIGH findings of Checkov and of Trivy for Terraform.
[Move your exceptions to the new format](CONSUMER-MIGRATION.md#scan-policy-and-occurrence-approval-migration)
says how to get the others. When you have reviewed the findings of all the tools, create the baseline from the root of your
repository:

```bash
pwsh -NoProfile -File scripts/create-baseline.ps1 -Tool all -TerraformDir . -CloudProvider aws -Force
```

- If a scanner runs and its report is missing or not valid, the script fails and keeps the baseline that you had. But if a scanner is not
  installed, or `SCAN_TFLINT_CONFIG` is not set, the script only gives a warning, and writes a new baseline without the entries of that scanner.
- Before you commit, check which tools ran, read the entries, and read the difference.
- `-MonorepoScope` limits the scan to some modules. The result is still written to the root of the repository, also when you
  start the script in a subfolder.
- A separate `-PolicyRoot` checkout must be outside the repository.

The baseline takes effect after it is merged:
see [When an exception takes effect](SUPPRESSION-GOVERNANCE.md#when-an-exception-takes-effect).

## If something goes wrong

| What you see | What to do |
|---|---|
| A message about the Bash version | Install Bash 4.4 or later, and put it on `PATH` before the system Bash or the WSL launcher |
| A Python error about the snapshot | Use a Python 3.11 or later from outside the repository. Check it with `python -E -P -c "import yaml, jsonschema"` |
| A tool inside the repository is refused | Move the program or the environment out of the repository. Do not use `SCAN_ALLOW_TOOL_ERRORS` |
| TFLint cannot start | Set `SCAN_TFLINT_CONFIG` and `SCAN_TFLINT_PLUGIN_DIR` again, and read the messages about the plug-in download |
| The Checkov settings are refused | Use only the [allowed settings](HOOK-REFERENCE.md). Extensions that run code and module downloads are refused |
| A push says that the policy is missing | Commit `.scanning/configs/.checkov.yaml`. A file that is only on disk is not enough |
| A formatter fails in a Terraform-only repository with Lefthook | Install Prettier, as in step 4 |
| An upload fails because of a permission | Add `actions: read` to every workflow file on the way. If a private repository has no code scanning, set `upload-sarif: false` |
| A commit fails without a finding | Read the messages about the tool or the report. An unfinished security scan blocks |
| Set-up changed your workflow files again | Put back your settings and your full SHA |
| A commit works in one terminal and fails in another program | [Keep the settings](#keep-the-settings-for-new-terminals-ides-and-git-clients), and start the program again |

[Fix a scanning problem](TROUBLESHOOTING.md) has more cases. A local error never means that the code is clean.

## Next step

[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md).
