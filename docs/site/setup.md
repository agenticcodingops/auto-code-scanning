# Setup from a clean machine

These commands follow the Bash quick start for macOS, Linux or Git Bash, and the repository gives separate PowerShell directions in the full guide ([Scan on your own computer](../QUICK-START-5MIN.md), [Complete set-up](../SETUP-GUIDE.md)).
The required floors are Git 2.0, Bash 4.4, Python 3.11, PowerShell 7, Lefthook 1.6 or pre-commit 3.2.0, and tool floors that vary by repository type ([Complete set-up](../SETUP-GUIDE.md#tool-versions)).
Install Terraform to match the consumer's `required_version`, and install a supported Node.js LTS release when Lefthook or application hooks require it ([Tools to install first](../PREREQUISITES.md#tools-by-repository-type)).
**Not verified here:** operating-system package installation is not specified as one portable command, and this pack did not provision a separate clean machine ([By operating system](../PREREQUISITES.md#by-operating-system)).

## 1. Create the external Python environment

The release docs pin PyYAML 6.0.3, jsonschema 4.26.0 and Checkov 3.4.5 ([Complete set-up](../SETUP-GUIDE.md#python-environments)).

```bash
python3 -m venv "$HOME/.venvs/auto-code-scanning"
. "$HOME/.venvs/auto-code-scanning/bin/activate"
python -m pip install PyYAML==6.0.3 jsonschema==4.26.0 checkov==3.4.5
```

Windows Git Bash uses `. "$HOME/.venvs/auto-code-scanning/Scripts/activate"` instead ([Scan on your own computer](../QUICK-START-5MIN.md#1-install-the-tools)).
C#, TypeScript and JavaScript also need Semgrep in an environment of its own, and C# needs the .NET SDK; setup does not check either ([Scan on your own computer](../QUICK-START-5MIN.md#1-install-the-tools)).

## 2. Check out the release and install locked scanners

The current release is `v3.2.0`. <!-- x-release-please-version -->
Its installer lock selects Trivy 0.76.2, TFLint 0.66.0 and Gitleaks 8.30.1 ([Complete set-up](../SETUP-GUIDE.md#tool-versions), [scanner lock](../../scripts/scanner-downloads.json)).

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

## 3. Create trusted external configuration

By default, the TFLint, ESLint and Prettier hooks require configuration outside the consumer checkout ([Scan on your own computer](../QUICK-START-5MIN.md#3-add-the-settings-files-for-the-tools)).

```bash
TRUSTED="$HOME/.config/auto-code-scanning/aws"
mkdir -p "$TRUSTED"
cp "$PLATFORM/configs/aws/.tflint.hcl" "$TRUSTED/tflint.hcl"
export SCAN_TFLINT_CONFIG="$TRUSTED/tflint.hcl"
export SCAN_TFLINT_PLUGIN_DIR="$TRUSTED/plugins"
```

Lefthook needs Prettier and Node.js with npm, including in Terraform-only repositories. With pre-commit on a Terraform-only repository, skip the formatter block below and add `--hooks-runner pre-commit` to the setup command in step 4 ([Tools to install first](../PREREQUISITES.md#tools-by-repository-type), [Complete set-up](../SETUP-GUIDE.md#4-add-the-settings-files-outside-your-repository)).

```bash
FORMAT_TOOLS="$HOME/.config/auto-code-scanning/formatters"
mkdir -p "$FORMAT_TOOLS"
npm install --prefix "$FORMAT_TOOLS" prettier@3.6.2
printf '{}\n' > "$FORMAT_TOOLS/prettier.json"
printf '**/schemas/**\n' > "$FORMAT_TOOLS/.prettierignore"
export SCAN_PRETTIER_BIN="$FORMAT_TOOLS/node_modules/.bin/prettier"
export SCAN_PRETTIER_CONFIG="$FORMAT_TOOLS/prettier.json"
```

Windows Git Bash must use the `prettier.cmd` file for `SCAN_PRETTIER_BIN` ([Scan on your own computer](../QUICK-START-5MIN.md#3-add-the-settings-files-for-the-tools)).
Replace `aws` with `azure` or `gcp`; TypeScript also needs external ESLint 9 or later and `SCAN_ESLINT_BIN` plus `SCAN_ESLINT_CONFIG` ([Scan on your own computer](../QUICK-START-5MIN.md#3-add-the-settings-files-for-the-tools)).
Persist these variables before using a new terminal, IDE or Git client ([Complete set-up](../SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients)).

## 4. Run setup in the consumer repository

The consumer must already be a Git repository, and setup overwrites its generated and vendored files and the caller workflows without prompting, so commit first and restore your own settings afterwards ([Scan on your own computer](../QUICK-START-5MIN.md#4-commit-your-work-then-run-set-up)).

```bash
# Application repository
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier starter

# Or Terraform on AWS
python "$PLATFORM/scripts/setup-scan-fix.py" --languages terraform --cloud-provider aws --tier starter
```

With `--hooks-runner pre-commit`, setup keeps an existing `.pre-commit-config.yaml`
without adding the template hooks. If required hooks are missing, verification runs
when `pwsh` is installed and setup ends with `SETUP COMPLETED WITH ERRORS`. Merge the
required hooks, settings and revisions from the [starter template](../../templates/starter/pre-commit-config.yaml)
into the existing file, then rerun the same setup command. The guide documents the
preserved runner file and exact template requirements ([prepare the pre-commit file](../UPGRADING.md#3-prepare-the-pre-commit-file)).

Success ends with `=== SETUP COMPLETE ===`; `SETUP COMPLETED WITH ERRORS` requires correction before adoption ([Scan on your own computer](../QUICK-START-5MIN.md#4-commit-your-work-then-run-set-up)).
Merge the documented report paths into `.gitignore` and LF rules into `.gitattributes` ([Scan on your own computer](../QUICK-START-5MIN.md#4-commit-your-work-then-run-set-up)).

## 5. Adopt in two reviewed changes

First commit policy and vendored files without `.github/workflows`, then merge that pull request ([Scan on your own computer](../QUICK-START-5MIN.md#5-commit-the-settings-and-open-the-first-pull-request)).
Next replace every workflow release tag and `scanning-repo-ref` with `SCAN_SHA`, set the provider, add the callers in a second pull request, and require their successful checks ([Scan on your own computer](../QUICK-START-5MIN.md#6-add-the-workflow-files-in-a-second-pull-request)).
**Not verified here:** this pack did not push those two pull requests into a separate consumer repository ([example adoption sequence](../../examples/terraform-repo/README.md#add-the-files-in-two-pull-requests)).
