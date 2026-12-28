# Tools to install first

This page is for the checks on your own computer. It says which tools you need, and why. If you use only the pull
request check on GitHub, you need none of them: see
[Add one file](../README.md#start-here-add-one-file).

What you need depends on three choices:

- What your repository holds: Terraform, application code (C# or TypeScript), or both.
- The program that runs the hooks: Lefthook (the default) or pre-commit. A **hook** is a program that Git
  runs before a commit or a push.
- Your operating system: Windows, macOS or Linux.

Install every tool outside the repository that you protect. The hooks refuse a
tool or Python environment inside the repository, even with
`SCAN_ALLOW_TOOL_ERRORS=1`.

You do not install Trivy, TFLint and Gitleaks by hand. The script `scripts/install-scanner.py` installs them. You
get that script when you download the release, in step 2 of [Scan on your own computer](QUICK-START-5MIN.md).

The supported versions are in one table, in [Complete set-up](SETUP-GUIDE.md#tool-versions).

## Tools every repository needs

| Tool | Why |
|---|---|
| Git | Repository, index and hooks. |
| Bash | The hook dispatcher (`hooks/dispatcher.sh`) and shell hooks. On Windows use Git Bash, not the WSL `bash` launcher. On macOS the system `/bin/bash` is too old: install one with Homebrew. |
| Python, with PyYAML and jsonschema | Set-up, the check of the settings file, and the copies that the hooks scan. Keep it in a virtual environment outside the repository. |
| PowerShell (`pwsh`) | Set-up runs `scripts/verify-scanning.ps1` on every system. Without `pwsh`, the Python set-up skips that check and can still print `SETUP COMPLETE`. On Windows the dispatcher also runs the PowerShell version of each hook. |
| Trivy | Installed by `scripts/install-scanner.py`. The `trivy-secrets` hook runs on every commit in every tier and runner. |
| Gitleaks | Installed by `scripts/install-scanner.py`. Lefthook runs `gitleaks` on every commit. With pre-commit, the standard and strict templates run it. |
| Lefthook **or** pre-commit | Runs the hooks. Install pre-commit in its own virtual environment, separate from the scanner environment: its `virtualenv` dependency can need a newer `packaging` than Checkov accepts. |

## Tools by repository type

| Tool | Terraform only | App only | Both | Why |
|---|---|---|---|---|
| Terraform CLI | Yes | No, see note 1 | Yes | Formatting and validation hooks; the set-up check looks for it. |
| TFLint | Yes | No, see note 1 | Yes | Push-time lint. Installed by `scripts/install-scanner.py`. Needs a trusted config outside the repository (`SCAN_TFLINT_CONFIG`, `SCAN_TFLINT_PLUGIN_DIR`). |
| Checkov | Yes | No, see note 1 | Yes | Push-time policy scan; the set-up check looks for it. Install it in the scanner virtual environment. |
| terraform-docs | pre-commit strict, aws, azure and gcp templates only | No | Same as Terraform only | The `terraform_docs` hook in those templates. Lefthook does not use it. |
| Semgrep | No | Yes | Yes | Lefthook runs `semgrep-csharp` on staged `.cs` files and `semgrep-typescript` on staged TS/JS files. Install it in [an environment of its own](SETUP-GUIDE.md#python-environments). |
| .NET SDK | No | C# only | C# only | Lefthook runs `dotnet-format` when you stage `.cs` or `.csproj` files, and `dotnet-build` at push. |
| Node.js and npm | Lefthook only, see note 2 | Lefthook | Lefthook | Installs Prettier and ESLint outside the repository. |
| Prettier | Lefthook only, see note 2 | Lefthook | Lefthook | Lefthook formats staged TS/JS, JSON, CSS, SCSS and Markdown. Set `SCAN_PRETTIER_BIN` and `SCAN_PRETTIER_CONFIG`. |
| ESLint | No | TypeScript with Lefthook | TypeScript with Lefthook | Lefthook lints staged TS/JS. Set `SCAN_ESLINT_BIN` and `SCAN_ESLINT_CONFIG`. |
| SQLFluff | Only if you commit `.sql` files with Lefthook | Same | Same | Lefthook runs `sqlfluff` on staged `.sql` files. |
| GitHub CLI (`gh`) | Optional | Optional | Optional | Only for the optional fix loop: set-up uses it to create labels and to check that secrets exist. |

Set-up does not check Semgrep, the .NET SDK, Prettier, ESLint or SQLFluff.
It can end with `SETUP COMPLETE` while one of them is missing. The first commit with a
matching file is then blocked. Check them yourself with
[these commands](SETUP-GUIDE.md#check-the-tools-that-set-up-does-not-check).

**Note 1.** The set-up check (`scripts/verify-scanning.ps1`)
always looks for Trivy, the hook manager, Python and Git. It skips Terraform, TFLint,
Checkov and `SCAN_TFLINT_CONFIG` only when all three are true: `scan-config.yaml` sets
`languages.terraform.enabled: false`, it enables another language (choose one with
`--languages` at set-up), and no `.tf` or `.tf.json` file is untracked and not ignored, or in
the index, `HEAD`, a local branch tip or a tag. Otherwise it requires them. The commit and push hooks
need those tools when `.tf` or `.tf.json` files change.

**Note 2.** A repository with only Terraform needs Prettier too, if it uses Lefthook. The Lefthook
file is the same for every tier and every language. Its `prettier` command
runs whenever you stage a `.json` or `.md` file, and set-up itself adds JSON files
(`.claude/settings.json`). Without `SCAN_PRETTIER_BIN` and `SCAN_PRETTIER_CONFIG`, that
commit is blocked. The pre-commit runner does not run Prettier.

A missing tool blocks the hook that needs it. The hooks do not skip a check silently: they
print `<tool> not found; scan incomplete` and exit 1. `SCAN_ALLOW_TOOL_ERRORS=1` turns
that into a warning for local experiments; never set it permanently.

## By operating system

### Windows

- Install Git for Windows (it includes Git Bash), Python 3.11 or later and PowerShell 7
  from your managed package source. Open a new PowerShell 7 terminal afterwards.
- Make sure `bash` resolves to Git Bash, not `C:\Windows\System32\bash.exe` (WSL).
- `scripts/install-scanner.py` supports Windows on x64 (AMD64) only. There are no
  `windows-arm64` entries in `scripts/scanner-downloads.json`.
- Windows builds each process's `PATH` from the system entries first, then the user
  entries. If a system-wide Python is installed, it can be found before your virtual
  environment. Check with `Get-Command python` in a new terminal: the interpreter
  found first must have PyYAML and jsonschema.

### macOS

```bash
brew install bash powershell python git lefthook terraform node
export PATH="$(brew --prefix bash)/bin:$PATH"
bash --version
```

`/bin/bash` on macOS is version 3.2, which the hooks reject.

### Linux

Install Bash, Git, Python with `venv` support, PowerShell 7, Terraform, Node.js and
your hook manager from your distribution's supported packages. Use `python3` where
these pages say `python` if that is your Python 3.11 command.

## Environment variables the hooks read

The hooks read trusted paths from environment variables. Each must be an absolute path
outside the repository.

| Variable | Needed when | Value set in Complete set-up |
|---|---|---|
| `PATH` | Always | Scanner virtual environment first, then `~/.local-scanning-tools/bin` (and the pre-commit environment if you use pre-commit). |
| `SCAN_TFLINT_CONFIG` | Terraform push hook, and the set-up check while Terraform is in scope (note 1) | `~/.config/auto-code-scanning/<provider>/tflint.hcl` |
| `SCAN_TFLINT_PLUGIN_DIR` | Same as above | `~/.config/auto-code-scanning/<provider>/plugins` |
| `SCAN_PRETTIER_BIN`, `SCAN_PRETTIER_CONFIG` | Lefthook, whenever formatted files are staged | `~/.config/auto-code-scanning/formatters/...` |
| `SCAN_ESLINT_BIN`, `SCAN_ESLINT_CONFIG` | Lefthook with TypeScript or JavaScript | `~/.config/auto-code-scanning/eslint/...` |

On Windows, `SCAN_PRETTIER_BIN` and `SCAN_ESLINT_BIN` must name the `.cmd` file, also when you
set them in Git Bash. Without `.cmd`, the hook stops with an error from version 3.2.0. In version
3.1.7 and earlier it reports `PASS` without checking the file, so an ESLint error does not block
the commit.

Variables set with `export` or `$env:` last only for the current terminal. A commit
from a new terminal, an IDE or a GUI Git client then fails. Make them permanent with
the commands in [Complete set-up](SETUP-GUIDE.md#keep-the-settings-for-new-terminals-ides-and-git-clients).

## Cost and run time

- The scans on GitHub run on GitHub-hosted runners in your repository, so they
  use your Actions minutes. How many depends on the size of the repository, how many folders
  hold Terraform, which languages and optional jobs (such as Snyk) you turn on, and how
  often you push. Measure your own first runs. This project publishes no estimate.
- For the time of a local check, [Make slow checks faster](PERFORMANCE-OPTIMIZATION.md#performance-targets)
  has the targets and says how they are checked. The hooks do not enforce them: a slow
  hook is not stopped.
- Trivy downloads its checks and TFLint downloads
  its rules on first use, so the first commit or push is slower than later ones.
- The optional fix loop uses your Anthropic account, through the
  `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` that you supply. `fix_loop.max_turns` limits each run, and
  `fix_loop.max_iterations` limits each pull request.

## Next step

[Scan on your own computer](QUICK-START-5MIN.md).
