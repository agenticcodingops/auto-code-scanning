# Getting started

Use this guide to add auto-code-scanning to a repository. A **consumer** is a repository
that uses the platform. A **hook** is a program Git runs before a commit or push.
**CI** (continuous integration) repeats security checks on the hosted pull request.
Start with scanning; enable the optional automatic fix workflow only after scans work.

- For a shorter path with fewer choices, use the [Quickstart](QUICK-START-5MIN.md).
- For the pull request check only, with nothing installed on your computer,
  [add one file](../README.md#start-here-add-one-file).

| Step | Result |
|---|---|
| [1. Prerequisites](#1-prerequisites) | The tools are on your computer |
| [2. Tier and runner](#2-choose-a-tier-and-runner), [3. languages](#3-choose-languages-and-repository-visibility) | You know which options to give setup |
| [4. Get the release](#4-obtain-and-pin-the-release) | A clone of the platform at a fixed commit, and the scanners |
| [5. Install local hooks](#5-install-local-hooks) | `=== SETUP COMPLETE ===` and hooks in your repository |
| [6. CI callers](#6-configure-ci-callers) | Workflow files ready for a second pull request |
| [7. Verify](#7-verify-setup) | A clean result from the verifier |
| [8. First commit](#8-make-the-first-scan-and-commit) | A commit that the hooks scanned |

[Suppressions](#9-suppressions-and-baselines), [upgrades](#10-upgrade-between-releases) and
[troubleshooting](#11-troubleshooting) are for later. To remove everything again, see
[uninstall](consumer-repo-setup-guide.md#uninstall).

> **Pin consumers to a release tag or commit SHA, never `@main`.** The current release is `v3.1.7`. <!-- x-release-please-version -->

## 1. Prerequisites

[Prerequisites](PREREQUISITES.md) says which of these tools your repository needs, why, and
how to install them on [Windows, macOS and Linux](PREREQUISITES.md#by-operating-system). For
CI minutes, local hook time and fix-loop model cost, see
[cost and run time](PREREQUISITES.md#cost-and-run-time).

Install tools outside the consumer checkout, including Python virtual environments
(isolated Python package directories). Verified tools inside the checkout, or links
into it, are refused even with `SCAN_ALLOW_TOOL_ERRORS=1`. Keep the platform clone
outside the consumer too.

These are the supported minimum versions, not a claim that every combination has been
tested. The **release lock** (`scripts/scanner-downloads.json`) names the exact version that
the platform's installer downloads. The scanner versions that CI uses are in
[version pinning](VERSION-PINNING.md#scanner-versions-in-the-terraform-scan).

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
| SQLFluff | 3+ |
| GitHub CLI (`gh`) | Current supported release |

The pre-commit templates use pre-commit-hooks v6.0.0 and pre-commit-terraform
v1.110.0; see the [upstream hook compatibility notes](HOOK-REFERENCE.md).

For those pre-commit templates, install `terraform-docs` from your managed package source
and check `terraform-docs --version` before staging Terraform. Lefthook does not
require it merely because its configuration tier is strict.

On all platforms check `bash --version`, `python --version`, `pwsh --version`,
`git --version` and, for Terraform, `terraform --version`. On macOS, put Homebrew's Bash
first on `PATH` in your shell startup file: the system `/bin/bash` is too old. Use `python3`
instead of `python` below if that is your Python 3.11+ command.

Install PyYAML, jsonschema and Checkov into an external environment. Example for
PowerShell (keep this environment active for subsequent steps):

```powershell
python -m venv "$HOME/.venvs/auto-code-scanning"
& "$HOME/.venvs/auto-code-scanning/Scripts/Activate.ps1"
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

macOS/Linux equivalent:

```bash
python3 -m venv "$HOME/.venvs/auto-code-scanning"
. "$HOME/.venvs/auto-code-scanning/bin/activate"
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

Install Lefthook from your managed package source. If choosing pre-commit instead,
keep it in a separate external environment: its virtualenv dependency can require
a newer `packaging` package than Checkov accepts. In PowerShell:

```powershell
python -m venv "$HOME/.venvs/acs-pre-commit"
& "$HOME/.venvs/acs-pre-commit/Scripts/python.exe" -m pip install pre-commit==4.7.0
$env:PATH = "$HOME/.venvs/auto-code-scanning/Scripts;$HOME/.venvs/acs-pre-commit/Scripts;$env:PATH"
pre-commit --version
```

macOS/Linux:

```bash
python -m venv "$HOME/.venvs/acs-pre-commit"
"$HOME/.venvs/acs-pre-commit/bin/python" -m pip install pre-commit==4.7.0
export PATH="$HOME/.venvs/auto-code-scanning/bin:$HOME/.venvs/acs-pre-commit/bin:$PATH"
pre-commit --version
```

These paths assume the scanner environment above. Keep its Python first on PATH
if using different paths, while making the separate runner available.

For C#, TypeScript or JavaScript, install Semgrep, also in an environment of its own: it
needs a different `jsonschema` version from the scanner environment. Add it to the end of
`PATH`. PowerShell:

```powershell
python -m venv "$HOME/.venvs/acs-semgrep"
& "$HOME/.venvs/acs-semgrep/Scripts/python.exe" -m pip install semgrep==1.184.0
$env:PATH = "$env:PATH;$HOME/.venvs/acs-semgrep/Scripts"
semgrep --version
```

macOS/Linux:

```bash
python -m venv "$HOME/.venvs/acs-semgrep"
"$HOME/.venvs/acs-semgrep/bin/python" -m pip install semgrep==1.184.0
export PATH="$PATH:$HOME/.venvs/acs-semgrep/bin"
semgrep --version
```

For C#, also install the .NET SDK that your project uses. The commands that install Trivy,
TFLint and Gitleaks follow in step 4, because they come from the platform clone.

## 2. Choose a tier and runner

A **tier** is a starting configuration, not a timer. Choose `standard` unless your
team needs a smaller initial set or stricter policy. The runner manifests and
`scan-config.yaml` are separate: changing a language's `enabled` flag does not
remove commands from the installed manifest.

| Tier | `fix_loop.enabled` | Terraform pre-commit template |
|---|---|---|
| starter | false | Secrets with Trivy, private-key detection, basic hygiene, Terraform formatting |
| standard | false | Adds Gitleaks, Trivy IaC, Terraform validation and push TFLint |
| strict | true | Adds full push IaC, strict Checkov, suppression validation and terraform-docs |

Lefthook installs the **same manifest for every tier**: secret gates, file-triggered
language/formatter hooks, and push Checkov, TFLint and .NET build. The tier does not
rewrite that manifest or set any threshold: each wrapper has its own. In particular,
Trivy's `trivy-iac-critical` hook is CRITICAL-only. The pre-commit tier templates are
Terraform-focused; add application hooks deliberately using [the hook reference](HOOK-REFERENCE.md).
See [tier upgrades](TIER-UPGRADE-GUIDE.md) for exact template differences.

## 3. Choose languages and repository visibility

For Terraform choose `--languages terraform --cloud-provider aws` (or `azure` / `gcp`).
For application code choose `--languages csharp,typescript`; combine all three for
a mixed repository. SQL linting is available locally with `sql`. Hosted application
security scanning uses Semgrep for C#/TypeScript and a separate secret scan; it
does not run all local formatters or SQLFluff.

**Code scanning.** The CI scans can upload their results to the Security > Code scanning view,
as SARIF (Static Analysis Results Interchange Format) reports. A public repository has that
view. For a private repository, check that code scanning is available and enabled. If it is
not, set `upload-sarif: false` on **both** callers; the scans and their gates still run.

An upload can fail while the scan passes. In the Terraform workflow, the separate Upload SARIF
job fails by default: if delivery must block merging, require that check and keep
`allow-sarif-upload-errors: false`. In the application
workflow, a failed upload does not fail the job, so read its log. In both, a missing report can
skip one upload, so check the expected categories too.

`fail-on-findings: false` relaxes only the finding thresholds. An incomplete scan still fails.

**Permissions.** Every explicit caller permission ceiling, including intermediate reusable callers,
needs `contents: read`, `actions: read` and `security-events: write`. Keep these even
when uploads are disabled: the called jobs request them unconditionally. The Terraform
caller also needs `pull-requests: write`, for its PR findings-comment job; no job in
the application-code caller currently uses it, though the shipped template still
requests it. Private SARIF uploads also read workflow-run metadata
and therefore need `actions: read`. Scanning alone needs no repository secrets.

## 4. Obtain and pin the release

Run from a directory **outside** your consumer. A release tag names a release;
a full commit SHA identifies its exact contents. Resolve the tag, then keep this
clone at that SHA. Keep the clone itself too: step 7 runs the verifier from it, and
later upgrades start from it. Put it somewhere durable, not in a temporary folder
that the system cleans. The commands below use PowerShell:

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

Inspect the release notes before choosing a release; `version.txt` on the fetched
default branch identifies the last release. If adopting a different release, set
`$Release` to its version without the `v` prefix before resolving the tag. If the
clone directory already exists, use a clean external clone or a different path.
The locked installers support Windows AMD64 (x64), not native Windows ARM64:
`scanner-downloads.json` has no `windows-arm64` entries. Do not assume these
commands support an ARM64 Python installation. Use a supported platform for this
path; no native Windows ARM64 installation has been verified here.

The installer verifies each archive against the committed SHA-256 before extracting
the binary. Do not substitute an unverified download script.

macOS/Linux:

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

Keep the resulting SHA for the caller workflows in step 6. `$Platform`, `PLATFORM`
and the `PATH` change above last only for this terminal. Set them again in a new
terminal, and make the `PATH` change permanent as shown at the end of step 5.

## 5. Install local hooks

This step has four parts: [provide the external configs](#provide-the-trusted-external-configs),
[keep the settings](#keep-the-settings-for-new-terminals-ides-and-git-clients),
[run setup](#run-setup) and [track the policy files](#track-the-policy-files).

### Provide the trusted external configs

The TFLint, Prettier and ESLint hooks use only configs that you keep outside the
repository, so that a pull request cannot change what they do.

**TFLint, for Terraform.** Review the selected
cloud configuration and its plugin sources and versions; it must contain no
`plugin_dir` setting. PowerShell:

```powershell
$Trusted = Join-Path $HOME '.config/auto-code-scanning/aws'
New-Item -ItemType Directory -Force $Trusted | Out-Null
Copy-Item "$Platform/configs/aws/.tflint.hcl" "$Trusted/tflint.hcl"
$env:SCAN_TFLINT_CONFIG = "$Trusted/tflint.hcl"
$env:SCAN_TFLINT_PLUGIN_DIR = "$Trusted/plugins"
```

macOS/Linux:

```bash
TRUSTED="$HOME/.config/auto-code-scanning/aws"
mkdir -p "$TRUSTED"
cp "$PLATFORM/configs/aws/.tflint.hcl" "$TRUSTED/tflint.hcl"
export SCAN_TFLINT_CONFIG="$TRUSTED/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$TRUSTED/plugins"
```

Use your selected provider consistently in these paths. Keep this configuration
and plugin cache outside contributor control. The copied in-repository TFLint
configuration is not used as trusted executable policy.

**Prettier, for every repository that uses Lefthook.** The Lefthook manifest also formats Markdown and JSON, including generated setup
files, even in Terraform-only repositories. Before the first commit, install
Prettier outside the consumer and supply an explicit external config. PowerShell:

```powershell
$FormatTools = Join-Path $HOME '.config/auto-code-scanning/formatters'
New-Item -ItemType Directory -Force $FormatTools | Out-Null
npm install --prefix $FormatTools prettier@3.6.2
'{}' | Set-Content -Encoding utf8 "$FormatTools/prettier.json"
'**/schemas/**' | Set-Content -Encoding utf8 "$FormatTools/.prettierignore"
$env:SCAN_PRETTIER_BIN = "$FormatTools/node_modules/.bin/prettier.cmd"
$env:SCAN_PRETTIER_CONFIG = "$FormatTools/prettier.json"
```

macOS/Linux:

```bash
FORMAT_TOOLS="$HOME/.config/auto-code-scanning/formatters"
mkdir -p "$FORMAT_TOOLS"
npm install --prefix "$FORMAT_TOOLS" prettier@3.6.2
printf '{}\n' > "$FORMAT_TOOLS/prettier.json"
printf '**/schemas/**\n' > "$FORMAT_TOOLS/.prettierignore"
export SCAN_PRETTIER_BIN="$FORMAT_TOOLS/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$FORMAT_TOOLS/prettier.json"
```

Skip that formatter provisioning only if choosing the Terraform pre-commit runner.
The external ignore file keeps vendored schemas byte-identical; merge its rule if
you already have an ignore file there. The trusted formatter runs from this external
directory, so a consumer's own `.prettierignore` does not supply this protection.

On Windows, `SCAN_PRETTIER_BIN` and `SCAN_ESLINT_BIN` must end in `.cmd`, also in Git Bash.
Without it, the hook reports `PASS` without checking the file.

**ESLint, for TypeScript or JavaScript.** This config starts with the recommended rules; add
your team's reviewed rules and plugins to it. PowerShell:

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

macOS/Linux:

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

[Application-code scanning](APP-CODE-SCANNING.md#trusted-application-tooling) explains the
external-tool boundary and the explicit trusted-repository alternative. The .NET build and
format hooks execute project logic; enable them only for repositories you trust.

### Keep the settings for new terminals, IDEs and Git clients

The `PATH` changes and `SCAN_*` variables above last only for the terminal you set them
in. A hook that cannot find them exits 1, so a commit from a new terminal, an IDE or a
GUI Git client is blocked with an error such as `Set SCAN_PRETTIER_BIN and
SCAN_PRETTIER_CONFIG to external trusted paths` or `SCAN_TFLINT_CONFIG must name a
trusted external config`. Save them for your user account. Use the paths you actually
created. Leave out the Prettier lines if you use the pre-commit runner, and add the
ESLint lines if you set those variables for TypeScript.

Windows, from PowerShell 7, in the same terminal where you set the variables (so
`$env:...` still holds the values). This writes user-level variables and needs no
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
cuts values longer than 1,024 characters. Windows puts system `PATH` entries before
user entries. If `Get-Command python` in a new terminal shows a system-wide Python
instead of the scanner environment, install `PyYAML==6.0.3 jsonschema==4.26.0` into
that interpreter too, because the hooks use the first `python` they find.

macOS, where zsh is the default shell. Append to `~/.zprofile` (replace `aws` with
your provider; on an Intel Mac, Homebrew is `/usr/local/bin/brew`):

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

Linux, with bash. Append the same lines, without the Homebrew line, to `~/.profile`.
A terminal opened from an existing desktop session does not read `~/.profile` until you
log out and back in; until then, run `. ~/.profile` in it:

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

Then:

- Open a new terminal and check `python --version`, `trivy --version` and
  `echo $SCAN_TFLINT_CONFIG` (in PowerShell, `$env:SCAN_TFLINT_CONFIG`).
- **Restart IDEs and GUI Git clients.** They read environment variables only when they
  start. On Windows, close every window of the program and start it again. On Linux,
  log out and back in: most desktop sessions read `~/.profile` only at login. On
  macOS, apps started from the Dock or Finder do not read `~/.zprofile`; start the
  IDE or Git client from a terminal (for example `code .`), or set the variables in
  the client's own settings.

### Run setup

Setup copies the hooks, schemas, shared scripts, provider policy, caller workflows and an
optional editor integration under `.claude/` into your repository, and installs the Git hooks.

1. Go to the root of your repository. It must already be a Git repository.
2. Commit your work, or save copies of the files that setup replaces. Setup overwrites these
   **without asking, on every run**, including edits you have not committed: `lefthook.yml`,
   `hooks/`, `schemas/`, the shared files under `scripts/`, `.scanning/configs/`, the caller
   workflows and the four shipped files in `.claude/hooks/`.
3. Run **one** setup command. This example is for Terraform on AWS and the standard tier.

   PowerShell:

   ```powershell
   python "$Platform/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard --hooks-runner lefthook
   ```

   macOS/Linux:

   ```bash
   python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier standard --hooks-runner lefthook
   ```

   For application code, replace the language and provider arguments with
   `--languages csharp,typescript`.
4. Expect this at the end, and exit code 0:

   ```text
   === SETUP COMPLETE ===
   Next: review scan-config.yaml; review caller workflow commit pins; test a commit.
   ```

   `=== SETUP COMPLETED WITH ERRORS ===` and a nonzero exit code mean that something failed.
   Read the messages above that line, then
   [troubleshooting](TROUBLESHOOTING.md#setup-verification-output). Do not continue before it
   is fixed.
5. Compare the replaced files with your copies, and put back your own reviewed settings. Leave
   the shared code as it is: it must match the release.

**To undo setup** before you commit:

1. Remove the Git hooks, as in step 2 of [uninstall](consumer-repo-setup-guide.md#uninstall).
2. Put back the files that setup replaced, from your copies or with `git restore <file>`.
3. Delete the files that setup added. `git status` also lists new files of your own, so compare
   with the list in step 3 of the same guide.

If you committed the installation, follow all of [uninstall](consumer-repo-setup-guide.md#uninstall).

#### Check the tools that setup does not check

Setup verifies Trivy, Python, Git, the hook runner and, for Terraform, Terraform, TFLint and
Checkov. It does **not** check Semgrep, the .NET SDK, Prettier, ESLint or SQLFluff. A missing
one blocks the first commit that needs it. In Bash (in PowerShell write `& $env:SCAN_ESLINT_BIN`
instead of `"$SCAN_ESLINT_BIN"`):

```bash
semgrep --version              # C#, TypeScript, JavaScript
dotnet --version               # C#
"$SCAN_ESLINT_BIN" --version   # TypeScript, JavaScript
"$SCAN_PRETTIER_BIN" --version # every repository that uses Lefthook
sqlfluff --version             # SQL
```

#### Setup options to know about

- **An existing `scan-config.yaml` is kept.** The language and provider arguments only shape a
  new file. If you already have one, edit `languages.<name>.enabled` and the `build` settings
  yourself. `--force` replaces the whole file, so review what you would lose first.
- **C# or TypeScript in a subfolder.** Set `languages.csharp.build.working_dir` to the solution
  directory, and `solution` relative to that directory (for example `api` and `App.slnx`). For
  TypeScript, set `languages.typescript.build.working_dir`.
- **Strict tier, scanning only.** The strict template sets `fix_loop.enabled: true`. Set it to
  `false` if you do not want the fix loop.
- **pre-commit instead of Lefthook.** Use `--hooks-runner pre-commit`. Setup then also installs
  a **push transaction adapter**: the `.git/hooks/pre-push` script that
  `hooks/pre-push.py --install-pre-commit` writes. It scans every ref Git is about to push,
  then passes the same input to pre-commit's own push hook, which it keeps as
  `.git/hooks/pre-push.pre-commit`. Do not replace it with a plain
  `pre-commit install --hook-type pre-push`.
- **A new language later.** CI reads the language selection from the base branch. Merge the
  change that enables a language before you add code in that language.

### Track the policy files

Track policy before the first push. Ignore runtime reports while retaining policy:

```gitignore
.scan-results/
.scan-baseline/tmp/
__pycache__/
.scanning/*
!.scanning/configs/
```

Merge these rules into your `.gitignore`. If an older rule ignores `.scanning/`
entirely, remove that rule or explicitly force-add `.scanning/configs/.checkov.yaml`.
The push scanner requires that policy in the pushed tree. Also track `scan-config.yaml`,
`hooks/`, `schemas/`, `scripts/`, your runner file, caller workflows and any editor
integration you keep. Never put tokens in these files.

Keep vendored shell files at LF line endings. Merge the following into the consumer's
`.gitattributes` before staging files, especially on Windows:

```gitattributes
*.sh text eol=lf
*.py text eol=lf
*.json text eol=lf
*.yaml text eol=lf
*.yml text eol=lf
```

## 6. Configure CI callers

A **caller** is a small workflow that invokes a reusable workflow. CI reads its settings
from the pull request's **base** branch, not from the pull request, so that a pull request
cannot weaken its own check. The first adoption therefore needs two pull requests:

1. **Settings first.** `scan-config.yaml`, `.scanning/configs/` and the hook files, without the
   new files in `.github/workflows/`. Step 8 makes this commit. Merge it.
2. **Callers second.** Start from the updated base, add the caller workflows, and open the
   pull request. Its checks are your first CI scan. Without the first pull request, language
   detection fails and the secret scan, which depends on it, cannot run.

After the checks have passed once, [require them](consumer-repo-setup-guide.md#branch-protection).

Setup copies callers that name the release tag. Before you commit them, replace the tag on
each platform `uses:` line with the full SHA from step 4, and set `scanning-repo-ref` to the
**same SHA**.

Setup always copies the application caller, and adds the Terraform caller when you select
`terraform`. They are **two separate files**, each with its own workflow name. Keep
them separate: combining both jobs in one caller can make their reusable concurrency
groups cancel each other. In each file, change these lines and leave the rest as shipped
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

For a private repository without code scanning, also add `upload-sarif: false` under
`with:` in both files.

Adapt the branch names in the triggers to yours. Each check appears on a pull request
as `<caller job> / <job name>`, for example `code-scan / Detect languages` or
`terraform-scan / Aggregate Results`. Branch protection matches those names, so if
you rename the caller job (`code-scan`, `terraform-scan`), update the required checks
too. The workflow `name:` groups the checks in the Checks tab and the Actions list.

Call `agenticcodingops/auto-code-scanning` directly, as above. You do not need your
own copy. If you do call a fork or mirror, set `scanning-repository` on the Terraform
caller to that repository as well: otherwise the scan still downloads its configs and
helper scripts from the upstream repository, at `scanning-repo-ref`. See
[version pinning](VERSION-PINNING.md#calling-a-fork-or-mirror).

A Terraform-only consumer may keep the app-code caller for its independent secret
scan. Do not disable `run-secret-scan` to work around an upload problem. For the
pre-commit runner, replace the platform repository's `rev:` tag with the same full
SHA as well.

The optional fix-loop is a separate adoption step:
[FIX-LOOP.md](FIX-LOOP.md) covers its base policy, label, named secrets and caller
boundary. When enabling it, pin its `uses:` and `scanning_repo_ref` together too.

## 7. Verify setup

Setup already ran the verifier once. Run it again after you change the configuration.
From the consumer root, run the verifier **from the external platform clone**;
setup does not vendor all of its dependencies. Choose your actual runner and tier:

```powershell
pwsh -NoProfile -File "$Platform/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier standard
$env:STRICT = '1'; python scripts/validate-scan-config.py
```

macOS/Linux:

```bash
pwsh -NoProfile -File "$PLATFORM/scripts/verify-scanning.ps1" -HooksRunner lefthook -Tier standard
STRICT=1 python scripts/validate-scan-config.py
```

Expect exit 0 and zero failed verifier checks. An optional missing `.trivyignore`
can produce a warning. If setup stopped while it showed the verifier's output, see
[verification output troubleshooting](TROUBLESHOOTING.md#setup-verification-output).

The verifier
skips Terraform, TFLint and Checkov tools, their configuration checks and TFLint
initialization only for an application-only repository. That means all three of:
`scan-config.yaml` sets `languages.terraform.enabled` to boolean `false`, it sets at
least one other language to `true`, and the repository has no `.tf` or `.tf.json`
files (in the index, in `HEAD`, a local branch tip or a tag, or untracked and not
ignored). A configuration that setup creates without `--languages` enables no
language, so it keeps the Terraform checks; setup leaves an existing configuration
as it is unless you pass `--force`. A missing or unparsable configuration, a missing
or non-boolean `languages.terraform.enabled` and an unavailable parser also keep
Terraform in scope.
Skipped checks are labeled with the reason and counted separately from passes.
Trivy, Python, Git, the selected runner and hook-installation checks remain required.
Without `-HooksRunner`, the verifier selects the runner whose configuration is the
only one present, or defaults to Lefthook if both or neither are present; an explicit
`-HooksRunner` always wins. Local tool versions come from PATH; they are not set by
`scan-config.yaml`.

This proves installation, not that every security rule was
exercised. The verifier checks the shipped runner template exactly, including pre-commit
revisions. With that alternative runner, verify the generated tag-based template
before replacing its platform `rev:` with the full SHA, then review that pin change
and exercise a real commit separately. Customized runner settings need separate review. See [consumer acceptance tests](TESTING-GUIDE-CONSUMING-REPO.md)
for Git transaction, application and hosted checks.

## 8. Make the first scan and commit

Use a real staged change so the commit scans more than setup files. In an
application-only repository, stage a change to a file in one of your enabled
languages, skip the three Terraform files below and go straight to the commit
commands: creating those files would bring the Terraform tools back into scope. For
Terraform, in a fresh local test repository, this minimal file needs no cloud
credentials:

```hcl
terraform {
  required_version = ">= 1.0"
}
```

Save that as `main.tf`. Save the variable in `variables.tf`:

```hcl
variable "example" {
  type        = string
  description = "A non-secret onboarding value."
  default     = "hello"
}
```

Reference it in `outputs.tf` so the push linter sees a complete, used declaration:

```hcl
output "example" {
  description = "The non-secret onboarding value."
  value       = var.example
}
```

Run these commands from the consumer root on any OS. The first one leaves the caller
workflows unstaged, because they belong in the second pull request
([step 6](#6-configure-ci-callers)):

```bash
git add -- . ':(exclude).github/workflows'
git diff --cached --name-only
git commit -m "chore: adopt security scanning"
```

Expect the secret checks to run and the commit to succeed. The output looks like this:

```text
[trivy-secrets] Scanning... (12 staged files)
[trivy-secrets] PASS: No findings above threshold
```

- A line that says `(skip)` means that the hook did not run. Look for the hook of the
  language you staged, for example `[semgrep-csharp]`.
- Lefthook and the standard and strict pre-commit tiers also run Terraform security checks at
  commit. The starter pre-commit tier only formats Terraform: use the scan below as well.
- If a formatter changed files with the pre-commit runner, inspect them, `git add` them and
  commit again.
- If the commit is blocked, see [troubleshooting](TROUBLESHOOTING.md).
- Hooks that report results write `.scanning/last-scan.json`. They run in parallel and share
  that file, so the last one wins.

For an on-demand Terraform scan (working tree rather than staged bytes):

```bash
python scripts/scan.py . --tools trivy --format json
```

Exit 0 means clean at the selected threshold, 1 means findings and 2 means a tool
error.

At commit, the security scanners read what you staged, not what is on disk. SQLFluff and the
formatters read the files on disk. At push, the scanners read the commits you push. See the
[hook reference](HOOK-REFERENCE.md) for exclusions and failure rules.

**Next:** open the first pull request with this commit, merge it, then open the second one with
the callers ([step 6](#6-configure-ci-callers)). To test the installation more thoroughly, use
the [acceptance tests](TESTING-GUIDE-CONSUMING-REPO.md).

## 9. Suppressions and baselines

Check `suppressions.file` in `scan-config.yaml` and use that registry path in
creation, validation and commits. Examples here use the default `.scan-suppressions.yaml`.

Fix new findings first. A **suppression** is an approved, expiring exception for an
exact finding. A **baseline** records reviewed existing debt so new occurrences
remain visible. Neither is a way to approve an incomplete scan. Both apply to the Terraform
CI gate and `scripts/scan.py`; the local Git hooks do not apply them when they scan.

Generate current fingerprints without hiding existing exceptions:

```bash
python scripts/scan.py . --skip-baseline --skip-suppressions --format json
```

This lists CRITICAL and HIGH findings from Checkov and the Trivy IaC scan only. For TFLint and
Trivy secret findings, see
[which findings it covers](SUPPRESSION-GOVERNANCE.md#scan-policy-and-occurrence-approval-migration).
For the entry format, approval and expiry rules, follow
[suppression governance](SUPPRESSION-GOVERNANCE.md#registry-format-schema-20).

Create a baseline from the consumer root after reviewing all selected tools:

```bash
pwsh -NoProfile -File scripts/create-baseline.ps1 -Tool all -TerraformDir . -CloudProvider aws -Force
```

The creator uses explicit passive Checkov policy and verified external tools and
Python. Missing/invalid reports fail and preserve an existing baseline. Review which
tools actually ran, the occurrence entries and the resulting diff before committing.
`-MonorepoScope` can restrict modules; default output remains at the repository root
when invoked from a subdirectory. A separate `-PolicyRoot` checkout must be external.

Pull-request policy comes from the **trusted base**: the exact base commit of the
pull request, which has already been reviewed and merged. CI reads configuration,
suppressions and baselines from it, never from the pull request's own changes. So an
exception added in the PR becomes effective only after merging into that base. Unchanged Checkov inline skips can
be honoured on the same base-approved resource or module with the same justification
and literal module source. New, changed, ambiguous or unsupported skips remain
findings. See [inline skip migration](CONSUMER-MIGRATION.md#trusted-base-inline-skip-migration).

## 10. Upgrade between releases

Read the release notes and [CHANGELOG.md](../CHANGELOG.md), especially breaking
changes. Resolve the new tag's full SHA into a clean external clone.
Re-vendor hooks, their complete library, scripts and schemas **byte for byte** from
that revision. For pre-commit, save the current runner config externally, then
prepare the new tier template with its tag-based `rev:` before setup: an existing
runner file is preserved, and the verifier requires exact template settings.
Run setup and template verification before restoring custom runner settings or
full-SHA hook pins. Setup also overwrites provider policy and caller templates;
save those files first and compare them afterwards.
Review and restore consumer-specific settings afterwards; do not silently preserve
modified shared code. Move every platform `uses:`, hook `rev:`, `scanning-repo-ref`
and optional `scanning_repo_ref` together to the new SHA. Review config/schema changes
and verify the generated template before applying full-SHA hook pins and reviewed
customizations. Validate and exercise the final configuration with a scanned
commit and hosted checks before merging; customized manifests need separate review.
[Migration](CONSUMER-MIGRATION.md), [version pinning](VERSION-PINNING.md) and
[BUMP-THE-SCAN.md](BUMP-THE-SCAN.md) cover older installations and rollback.

## 11. Troubleshooting

| Symptom | Next action |
|---|---|
| Bash version diagnostic | Install Bash 4.4+ and put it before the system Bash/WSL launcher on PATH |
| Python snapshot error | Use external Python 3.11+; check `python -E -P -c "import yaml, jsonschema"` |
| Tool rejected inside checkout | Move the executable/environment outside both consumer and snapshot; do not use the tool-error override |
| TFLint setup failure | Restore external `SCAN_TFLINT_CONFIG` and `SCAN_TFLINT_PLUGIN_DIR`; review plugin download diagnostics |
| Checkov policy rejected | Use the passive key allowlist in [the hook reference](HOOK-REFERENCE.md); executable extensions and module downloads are rejected |
| Push says policy missing | Track `.scanning/configs/.checkov.yaml` in the pushed commit; a worktree-only file is insufficient |
| Formatter fails in Terraform-only Lefthook setup | Provision external Prettier: the manifest also formats JSON and Markdown |
| SARIF permission error | Grant `actions: read` through every caller ceiling; if private code scanning is unavailable set `upload-sarif: false` |
| Commit fails without a finding | Read snapshot/report/tool diagnostics; incomplete security scans block by default |
| Setup rerun changed callers | Review generated files and restore your full SHA pins after setup |
| Commit works in one terminal but fails in a new terminal, IDE or GUI client | Make `PATH` and `SCAN_*` permanent and restart the program: [keep the settings](#keep-the-settings-for-new-terminals-ides-and-git-clients) |

More cases: [TROUBLESHOOTING.md](TROUBLESHOOTING.md). Local errors never justify
assuming the scan was clean; CI scanner/report health remains mandatory.
