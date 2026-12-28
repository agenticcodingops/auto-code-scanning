# Quickstart

This is the shortest path to scans on your own computer at every commit and push, and
the hosted scans on every pull request. It takes a few minutes plus tool downloads.
[Getting started](SETUP-GUIDE.md) explains every step and option; use it when something
here does not fit your case.

Do you only want the pull request check, with nothing installed on your computer? Then
[add one file](../README.md#start-here-add-one-file) and skip this page.

> **Pin consumers to a release tag or commit SHA, never `@main`.** The current release is `v3.1.7`. <!-- x-release-please-version -->

A **hook** is a program that Git runs before a commit or a push. If a hook cannot find a
tool it needs, it blocks. So install every tool for the languages in your repository
before you commit, not only the ones setup checks.

The commands use Bash (macOS, Linux or Git Bash). [Getting started](SETUP-GUIDE.md)
has the PowerShell version of steps 1 to 4.

## 1. Install the prerequisites

| Your repository | Install |
|---|---|
| Every repository | Git, Bash 4.4 or later, Python 3.11 or later, PowerShell 7, Lefthook, Node.js with npm |
| Terraform | Also Terraform |
| C# | Also the .NET SDK your project uses, and Semgrep (below) |
| TypeScript or JavaScript | Also Semgrep (below) and ESLint (step 3) |

[Prerequisites](PREREQUISITES.md) says why each one is needed and how to get it on
Windows, macOS and Linux.

Create the scanner environment outside your repository. On Windows, Python puts its
programs under `Scripts`, not `bin`, so use the block for your system.

```bash
# macOS or Linux
python3 -m venv "$HOME/.venvs/auto-code-scanning"
. "$HOME/.venvs/auto-code-scanning/bin/activate"
```

```bash
# Windows Git Bash
python -m venv "$HOME/.venvs/auto-code-scanning"
. "$HOME/.venvs/auto-code-scanning/Scripts/activate"
```

Then, on every system:

```bash
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

**C#, TypeScript or JavaScript only:** install Semgrep in an environment of its own.
It needs a different `jsonschema` version from the scanner environment. Put it at the
end of `PATH`, so that the hooks still find the scanner environment's Python first:

```bash
python -m venv "$HOME/.venvs/acs-semgrep"
SEMGREP_BIN="$HOME/.venvs/acs-semgrep/bin"
[ -d "$HOME/.venvs/acs-semgrep/Scripts" ] && SEMGREP_BIN="$HOME/.venvs/acs-semgrep/Scripts"   # Windows
"$SEMGREP_BIN/python" -m pip install semgrep==1.184.0
export PATH="$PATH:$SEMGREP_BIN"
semgrep --version
```

## 2. Clone the platform at the release and install the scanners

Keep this clone; you run the verifier and later upgrades from it.

```bash
PLATFORM="$HOME/tools/auto-code-scanning"
git -c core.autocrlf=false clone https://github.com/agenticcodingops/auto-code-scanning.git "$PLATFORM"
git -C "$PLATFORM" checkout --detach "v3.1.7^{commit}"  # x-release-please-version
SCAN_SHA="$(git -C "$PLATFORM" rev-parse HEAD)"; echo "$SCAN_SHA"
python "$PLATFORM/scripts/install-scanner.py" trivy
python "$PLATFORM/scripts/install-scanner.py" tflint
python "$PLATFORM/scripts/install-scanner.py" gitleaks
export PATH="$HOME/.local-scanning-tools/bin:$PATH"
```

## 3. Provide the trusted external configs

By default, the TFLint, ESLint and Prettier hooks only use configs that live outside
your repository.

**Every repository: Prettier.** Lefthook formats staged JSON and Markdown too, not only
code:

```bash
FORMAT_TOOLS="$HOME/.config/auto-code-scanning/formatters"
mkdir -p "$FORMAT_TOOLS"
npm install --prefix "$FORMAT_TOOLS" prettier@3.6.2
printf '{}\n' > "$FORMAT_TOOLS/prettier.json"
printf '**/schemas/**\n' > "$FORMAT_TOOLS/.prettierignore"
export SCAN_PRETTIER_BIN="$FORMAT_TOOLS/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$FORMAT_TOOLS/prettier.json"
# Windows needs the .cmd file; elsewhere it does not exist and this line does nothing
[ -f "$SCAN_PRETTIER_BIN.cmd" ] && SCAN_PRETTIER_BIN="$SCAN_PRETTIER_BIN.cmd"
```

**Terraform: TFLint.** Replace `aws` with `azure` or `gcp` if needed:

```bash
TRUSTED="$HOME/.config/auto-code-scanning/aws"
mkdir -p "$TRUSTED"
cp "$PLATFORM/configs/aws/.tflint.hcl" "$TRUSTED/tflint.hcl"
export SCAN_TFLINT_CONFIG="$TRUSTED/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$TRUSTED/plugins"
```

**TypeScript or JavaScript: ESLint.** This starts with the recommended rules; add your
team's rules to the config file later:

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
[ -f "$SCAN_ESLINT_BIN.cmd" ] && SCAN_ESLINT_BIN="$SCAN_ESLINT_BIN.cmd"   # Windows
```

On Windows, keep the `.cmd` ending. Without it, the two hooks stop with an error from version
3.2.0. In version 3.1.7 and earlier they report `PASS` without checking the file, so an ESLint
error does not block the commit.

These settings last only for this terminal. Before you commit from an IDE or a new
terminal, make them permanent:
[keep the settings](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients).

## 4. Run setup once

From the root of your repository (it must be a Git repository). Setup overwrites
`lefthook.yml`, vendored `hooks/`, `schemas/` and `scripts/` files, provider policy and
caller workflows without asking, so commit or save your changes first.

**(a) Application repository (C# and/or TypeScript).** Name only the languages you use:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier starter
```

**(b) Terraform repository:**

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier starter
```

Expect this at the end:

```text
=== SETUP COMPLETE ===
Next: review scan-config.yaml; review caller workflow commit pins; test a commit.
```

If it says `SETUP COMPLETED WITH ERRORS`, read the messages above it and
[Troubleshooting](TROUBLESHOOTING.md#setup-verification-output).

Setup does not check Semgrep, the .NET SDK, ESLint or Prettier. Check the ones your
languages need yourself:

```bash
semgrep --version              # C#, TypeScript, JavaScript
dotnet --version               # C#
"$SCAN_ESLINT_BIN" --version   # TypeScript, JavaScript
"$SCAN_PRETTIER_BIN" --version # every repository
```

If your C# solution or your `package.json` is not in the root of the repository, set
`build.working_dir` for that language in `scan-config.yaml`: see
[application-code scanning](APP-CODE-SCANNING.md#1-enable-a-language).

Then add these lines to `.gitignore` and `.gitattributes` (the
[examples](../examples/) contain both files):

```gitignore
.scan-results/
.scan-baseline/tmp/
__pycache__/
.scanning/*
!.scanning/configs/
```

```gitattributes
*.sh text eol=lf
*.py text eol=lf
*.json text eol=lf
*.yaml text eol=lf
*.yml text eol=lf
```

## 5. Make the first scanned commit

Leave the caller workflows that setup copied into `.github/workflows/` out of this
commit; step 6 adds them in a second pull request:

```bash
git add -- . ':(exclude).github/workflows'
git commit -m "chore: adopt security scanning"
```

The hooks run before the commit is recorded. A clean result looks like:

```text
[trivy-secrets] Scanning... (12 staged files)
[trivy-secrets] PASS: No findings above threshold
```

The language hooks run only when you stage a file of that language. So also commit a
small change to a `.cs`, `.ts` or `.tf` file now, and look for its hook in the output,
for example `[semgrep-csharp]`.

A blocked commit names the hook, each finding and a summary, then Git stops:

```text
[trivy-secrets]   CRITICAL  aws-access-key-id  config/settings.json:4-4
[trivy-secrets]     AWS Access Key ID
[trivy-secrets] FAIL: 1 findings (1 critical, 0 high, 0 medium, 0 low)
```

Read it as: severity, rule, `file:first-line-last-line`, then the rule's title. Fix the
file, `git add` it and commit again. An error such as `trivy not found; scan
incomplete` is not a finding: a tool or setting is missing, and the commit is blocked
until you fix it. See [Troubleshooting](TROUBLESHOOTING.md).

## 6. Add the CI scan

Setup copied caller workflows into `.github/workflows/`: `code-security-scan.yml`
always, and `terraform-scan.yml` for Terraform. Replace the release tag on each `uses:`
line, and the `scanning-repo-ref` value in `terraform-scan.yml`, with the full SHA you
printed in step 2:

```yaml
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<full-sha> # v3.1.7 x-release-please-version
    with:
      scanning-repo-ref: "<full-sha>"
```

In `terraform-scan.yml`, set `cloud-provider` to your provider. If your repository is
private and has no code scanning, add `upload-sarif: false` under `with:` in each file.

The CI scan reads `scan-config.yaml` from the pull request's **base** branch. So use
two pull requests:

1. A first pull request with `scan-config.yaml`, `.scanning/configs/` and the hook
   files, **without** the files in `.github/workflows/`. Merge it.
2. A second pull request that adds the caller workflows. Its checks are your first CI
   scan.

The [example repositories](../examples/) show the finished files.

## Undo it

Before the first commit, `lefthook uninstall` removes the Git hooks, and `git status`
shows the files that setup added. To remove a finished installation, follow
[uninstall](consumer-repo-setup-guide.md#uninstall).

## Next steps

- Require the checks before merging: [branch protection](consumer-repo-setup-guide.md#branch-protection).
- Raise the tier when you are ready: [tier upgrades](TIER-UPGRADE-GUIDE.md).
- Only then consider the optional [fix loop](FIX-LOOP.md).
