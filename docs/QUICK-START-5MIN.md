# Scan on your own computer

You get checks that run when you commit and when you push, so that you find a problem before it
leaves your computer. This part is optional: the pull request check from
[Add one file](../README.md#start-here-add-one-file) works without it.

You need a Git repository on GitHub and permission to install programs. The steps take a few minutes, plus
the time to download the tools. The commands use Bash: macOS, Linux, or Git Bash on Windows. For PowerShell
commands and for every option, use [Complete set-up](SETUP-GUIDE.md) in place of this page.

The commands install release `v3.2.0`. Always use a release tag or a commit SHA, never `@main`. <!-- x-release-please-version -->

A **hook** is a program that Git runs before a commit or a push. If a hook cannot find a
tool that it needs, it blocks. So install every tool for the languages in your repository
before you commit, not only the ones that set-up checks.

## 1. Install the tools

| Your repository | Install |
|---|---|
| Every repository | Git, Bash 4.4 or later, Python 3.11 or later, PowerShell 7, Lefthook, Node.js with npm |
| Terraform | Also Terraform |
| C# | Also the .NET SDK your project uses, and Semgrep (below) |
| TypeScript or JavaScript | Also Semgrep (below) and ESLint (step 3) |

[Tools to install first](PREREQUISITES.md) says why each one is needed and how to get it on
Windows, macOS and Linux. Three more scanners come in step 2, with a script.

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

For C#, TypeScript or JavaScript, also install Semgrep, in an environment of its own.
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

## 2. Get the release and install the scanners

This downloads the release into a folder outside your repository, and installs Trivy, TFLint and Gitleaks.
Keep the folder: you use it again to check the set-up and to upgrade. The command prints the commit SHA of the
release. You need it in step 6.

```bash
PLATFORM="$HOME/tools/auto-code-scanning"
git -c core.autocrlf=false clone https://github.com/agenticcodingops/auto-code-scanning.git "$PLATFORM"
git -C "$PLATFORM" checkout --detach "v3.2.0^{commit}"  # x-release-please-version
SCAN_SHA="$(git -C "$PLATFORM" rev-parse HEAD)"; echo "$SCAN_SHA"
python "$PLATFORM/scripts/install-scanner.py" trivy
python "$PLATFORM/scripts/install-scanner.py" tflint
python "$PLATFORM/scripts/install-scanner.py" gitleaks
export PATH="$HOME/.local-scanning-tools/bin:$PATH"
```

## 3. Add the settings files for the tools

TFLint, ESLint and Prettier read their settings only from files outside your
repository, unless you change that. Do the parts that fit your code.

### Prettier, for every repository

Lefthook formats staged JSON and Markdown too, not only code:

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

### TFLint, for Terraform

Replace `aws` with `azure` or `gcp` if needed:

```bash
TRUSTED="$HOME/.config/auto-code-scanning/aws"
mkdir -p "$TRUSTED"
cp "$PLATFORM/configs/aws/.tflint.hcl" "$TRUSTED/tflint.hcl"
export SCAN_TFLINT_CONFIG="$TRUSTED/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$TRUSTED/plugins"
```

### ESLint, for TypeScript or JavaScript

This starts with the recommended rules. You can add your
team's rules to the settings file later:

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

### Keep the settings

On Windows, keep the `.cmd` ending. Without it, the Prettier and ESLint hooks stop with an error from version
3.2.0. In version 3.1.7 and earlier they report `PASS` without checking the file, so an ESLint
error does not block the commit.

These settings last only for this terminal. Before you commit from an IDE or a new
terminal, [make them permanent](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients).

## 4. Commit your work, then run set-up

Commit or save your changes first. Set-up replaces these files without asking: `lefthook.yml`, the copied files in
`hooks/`, `schemas/` and `scripts/`, the scanner settings for your cloud, and the workflow files.

If you already have Git hooks of your own in `.git/hooks/`, copy them to another place too, because a commit does not save them.
Lefthook renames your `pre-commit` and `pre-push` hooks to `.old`, and they no longer run. If Git uses another folder for hooks
(`core.hooksPath`), copy the hooks in that folder too: Lefthook 2.1 and later refuses to install, and earlier versions rename the hooks there.

> **Did you already add a workflow file?** Set-up replaces the file that you added in "Add one file":
> `.github/workflows/terraform-scan.yml` or `.github/workflows/code-security-scan.yml`. Its settings are gone, and a
> release tag stands in place of your pinned commit. In step 6 you put back your `cloud-provider`, your
> other settings and your pins.

Run set-up from the root of your repository. For C# or TypeScript, name only the languages that you use:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier starter
```

For Terraform, name your cloud:

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier starter
```

You see this at the end:

```text
=== SETUP COMPLETE ===
Next: review scan-config.yaml; review caller workflow commit pins; test a commit.
```

If it says `SETUP COMPLETED WITH ERRORS`, read the messages above it and
[Fix a scanning problem](TROUBLESHOOTING.md#setup-verification-output).

Set-up does not check Semgrep, the .NET SDK, ESLint or Prettier. Check the ones your
languages need yourself:

```bash
semgrep --version              # C#, TypeScript, JavaScript
dotnet --version               # C#
"$SCAN_ESLINT_BIN" --version   # TypeScript, JavaScript
"$SCAN_PRETTIER_BIN" --version # every repository
```

If your C# solution or your `package.json` is not in the root of the repository, set
`build.working_dir` for that language in `scan-config.yaml`: see
[Scan application code](APP-CODE-SCANNING.md#2-tell-the-checks-where-your-project-is).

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

## 5. Commit the settings and open the first pull request

You add the new files in two pull requests, because the scan on GitHub reads its settings from the
branch that you merge into. The settings must be there first.

<p align="center">
  <img src="images/two-pull-requests.svg" width="520" alt="Two pull requests, settings first. Pull request 1 adds the settings: scan-config.yaml, .scanning/configs, hooks, schemas and scripts. Merge it into main. Pull request 2 adds the workflow files in .github/workflows. Its scan reads the settings from main.">
</p>

Leave the workflow files out of this commit:

```bash
git switch -c adopt-scanning
git add -- . ':(exclude).github/workflows'
git commit -m "chore: adopt security scanning"
```

The hooks run before Git records the commit. A clean result looks like this:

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

Each line shows the severity, rule, `file:first-line-last-line`, and then the rule's title. Fix the
file, `git add` it and commit again. An error such as `trivy not found; scan
incomplete` is not a finding: a tool or setting is missing, and the commit is blocked
until you correct it. See [Fix a scanning problem](TROUBLESHOOTING.md).

Push the branch, open the pull request and merge it.

## 6. Add the workflow files in a second pull request

Set-up wrote `code-security-scan.yml` into `.github/workflows/` for every repository, and also
`terraform-scan.yml` for Terraform.

1. Make a new branch from your updated `main`.
2. If you had a workflow file before, run `git diff .github/workflows` to see what set-up changed. Put back your
   `cloud-provider` and your other settings. You can also keep your own file, if it
   names the same release: `git restore <file>` brings it back.

   Does your file have a `languages:` line, as the C# and TypeScript file from "Add one file" does? Remove it, or
   name `csharp`, `typescript` or both there. Use `typescript` for JavaScript too. No other value works, so do not add
   `sql` or `terraform`. GitHub then follows this line and not `scan-config.yaml`, so it does not
   scan a language that is missing there.
3. Replace the release tag on each `uses:` line with the full SHA from step 2. In `terraform-scan.yml`, replace
   the value of `scanning-repo-ref` too:

   ```yaml
       uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<full-sha> # v3.2.0 x-release-please-version
       with:
         scanning-repo-ref: "<full-sha>"
   ```

4. In `terraform-scan.yml`, set `cloud-provider` to `aws`, `azure` or `gcp`.
5. Look at the branch names under `on:`. The shipped files scan only pull requests into `main` and `develop`, and pushes to
   `main`. If your branches have other names, change them, or no scan runs.
6. If your repository is private and has no code scanning, add `upload-sarif: false` under `with:` in each file.
7. Commit the workflow files, push and open the pull request.

The checks of this pull request use the settings that you merged in step 5. If the scan passes, merge it. Then
[make the check required](CI-ONLY.md#4-merge-then-require-the-check), if you have not done that yet.
The [example repositories](../examples/) show the finished files.

## Undo it

Before the first commit, `lefthook uninstall` removes the Git hooks, and `git status`
shows the files that set-up added. To remove a finished installation, follow
[Remove the set-up](consumer-repo-setup-guide.md#uninstall).

## Next step

[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md) to see that the checks block what they should.
