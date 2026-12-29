# Local checks, one by one

This page describes each local check: what it reads, when it runs, what blocks and which settings it has. A **hook** is
a program that Git runs before a commit or a push.

To install the hooks, follow [Scan on your own computer](QUICK-START-5MIN.md). If a hook stops you, see
[Fix a scanning problem](TROUBLESHOOTING.md).

## Find a hook

| Hook | What it checks | When | What blocks |
|---|---|---|---|
| [`trivy-secrets`](#trivy-secrets) | Secrets in the staged files | Commit | Any secret |
| [`gitleaks`](#gitleaks) | Secrets in the staged files | Commit | Any match |
| [`trivy-iac-critical`](#trivy-iac-critical) | Terraform | Commit | CRITICAL |
| [`validate-suppressions`](#validate-suppressions) | The exceptions file | Commit | An entry that is not valid |
| [`validate-scan-config`](#validate-scan-config) | `scan-config.yaml` | Commit | A file that is not valid |
| [`trivy-iac-full`](#trivy-iac-full) | Terraform | Push | Any severity |
| [`checkov`](#checkov) | Terraform | Push | What your Checkov settings say |
| [`checkov-strict`](#checkov-strict) | Terraform | Push | CRITICAL, HIGH, or no severity |
| [`tflint`](#tflint) | Terraform | Push | Any issue |
| [`snyk-iac`](#snyk-iac) | Terraform | Push | Any severity |
| [`semgrep-csharp`](#semgrep-csharp) | C# | Commit | Any finding |
| [`dotnet-format`](#dotnet-format) | The format of C# | Commit | A file with the wrong format |
| [`dotnet-build`](#dotnet-build) | C#, with a build | Push | An error of the build or the analysers |
| [`semgrep-typescript`](#semgrep-typescript) | TypeScript, JavaScript | Commit | Any finding |
| [`eslint`](#eslint) | TypeScript, JavaScript | Commit | An error that ESLint cannot correct |
| [`prettier`](#prettier) | The format of several file types | Commit | An error of Prettier |
| [`sqlfluff`](#sqlfluff) | SQL | Commit | Any issue |

Your runner decides which hooks run. With pre-commit, the tier decides too: see
[Move to a stricter tier](TIER-UPGRADE-GUIDE.md#what-each-tier-blocks).

Both runners start the same program, `hooks/dispatcher.sh <hook>`. On macOS and Linux it runs `hooks/<hook>.sh`. On
Windows with PowerShell it runs `hooks/<hook>.ps1`.

## Commit hooks
<a id="pre-commit-hooks"></a>

### trivy-iac-critical

Looks for CRITICAL mistakes in Terraform settings with Trivy. It finds the folders with changed Terraform files, and
scans only those.

- With Lefthook, this hook starts only when you stage a `.tf` file. If a commit has only `.tf.json` files, the first Terraform check is at push.
- Options: `--skip-check-update`, `--severity CRITICAL`, `--exit-code 1`, `--quiet`.
- If the database of Trivy is locked, the hook waits 2 seconds and tries once more.
- It needs Python 3.11 or newer to copy the staged files. Without it, the hook blocks before Trivy starts, even with
  `SCAN_ALLOW_TOOL_ERRORS=1`.

### trivy-secrets

Looks for passwords, API keys and other secrets with Trivy. There is no limit by severity: any finding blocks.

- Options: `--scanners secret`, `--exit-code 1`, `--format json`, `--skip-db-update`, `--quiet`.
- If the database is locked, it tries once more, as `trivy-iac-critical` does.
- If the hook cannot copy a staged file, it gives a warning and skips that file.

### gitleaks

Looks for secrets with Gitleaks 8.19 or newer (`gitleaks git --staged`). It prints the rule, the file and the line of
each finding, but not the secret.

- Options: `--report-format json --report-path - --redact --no-banner --exit-code 1 --log-level error`.
- A mistake in the Gitleaks settings is an unfinished scan, and blocks by default.
- A findings report that is not valid blocks, even with `SCAN_ALLOW_TOOL_ERRORS=1`. A secret that Gitleaks found stays a
  finding.

Gitleaks and Trivy find different patterns: see
[the comparison](../archive/SECRET-SCANNER-EVALUATION.md). The scan on GitHub looks for secrets only with Trivy, at HIGH
and CRITICAL.

### validate-suppressions

Checks the exceptions file, `.scan-suppressions.yaml`, with `hooks/validate-suppressions.py`. It needs Python with PyYAML.
It checks that:

- the YAML is valid;
- each entry has all the required fields;
- `expires_date` is a valid ISO date, at most 180 days after `approved_date`, or fewer if `max_expiry_days` in the file says so;
- `approved_by` is there when the severity is HIGH or CRITICAL;
- `rule_id` has the right form for its tool. For Checkov that is `CKV_*` or `CKV2_*`. For Trivy it is `AVD-*` or the
  lower-case name of a secret rule, and from version 3.2.0 also a name such as `AWS-0107`;
- no two entries have the same `rule_id`, `tool` and `fingerprint`.

This hook does not report an entry that has expired. `python scripts/validate-suppressions.py --ci` and the
Terraform scan on GitHub reject it.

### validate-scan-config

Compares `scan-config.yaml` with `schemas/scan-config.schema.json`, through `scripts/validate-scan-config.py`. It runs only
when you stage `scan-config.yaml`, and it reads the staged file.

- A file that is not valid blocks. For example, `fix_loop.claude_code_action_ref` must be a full commit SHA of 40
  characters for `anthropics/claude-code-action`.
- It needs Python, PyYAML, `jsonschema` and the schema. If one is missing, the hook blocks. `SCAN_ALLOW_TOOL_ERRORS=1`
  lets a commit through when one of these is missing, but not when the file is wrong.
- The scan on GitHub does not run this check. Neither of them reports a language name with a spelling mistake. If `csharp` or `typescript` is
  misspelt, GitHub does not scan that language, and the result can still be green. After your change is merged, look at the next pull request: it shows one `Semgrep`
  job for each of these two that is on. `terraform` and `sql` have no `Semgrep` job.
- Set-up copies `schemas/` into your repository. If you deleted it, copy it again from [your copy of the platform](SETUP-GUIDE.md#3-get-the-release-and-the-scanners), at the
  release that you use. Set-up would also replace other files.

## Push hooks
<a id="pre-push-hooks"></a>

### trivy-iac-full

Looks for mistakes in Terraform settings with Trivy. CRITICAL, HIGH, MEDIUM and LOW all block.

- Options: `--skip-check-update`, `--exit-code 1`, `--quiet`.
- It tries again and finds the changed folders in the same way as `trivy-iac-critical`.

### checkov

Compares Terraform with the security policies of Checkov. All its checks are on, and
`.scanning/configs/.checkov.yaml` names the ones to skip.

- Options: `--config-file` (a checked, temporary copy of that file), `--framework terraform`, `--output json`,
  `--quiet`, `--compact`.
- It accepts [only some of the Checkov settings](#settings-that-checkov-accepts).
- If the pushed commit has no `.scanning/configs/.checkov.yaml`, the push is blocked.

### checkov-strict

Runs Checkov with the same settings file, and blocks on CRITICAL and HIGH. Only the strict tier uses it.

A finding without a severity counts as HIGH. Checkov gives its own checks no severity unless you have an API key for its
platform. So any failed check of Checkov blocks here, as it does in the Terraform scan on GitHub. The push
passes only when Checkov rates every finding MEDIUM or LOW. Releases up to v3.1.6 reported `PASS` for findings without a severity.

### tflint

Looks for mistakes, old syntax and wrong names in Terraform, with the rules of your cloud. It runs once for each
Terraform folder.

It needs two paths outside your repository: `SCAN_TFLINT_CONFIG`, an HCL file with the settings, and
`SCAN_TFLINT_PLUGIN_DIR`, the folder with the plug-ins. It does not load such a file from the pushed commits, because the
file can run code. See [Complete set-up](SETUP-GUIDE.md#tflint-for-terraform).

### snyk-iac

Scans Terraform with Snyk (`snyk iac test`). CRITICAL, HIGH, MEDIUM and LOW all block. This hook is optional: it is a comment in the
standard and strict templates, and you can leave it like that.

To use it:

1. You need a Snyk licence with an API token, and Node.js with npm.
2. Install the tool and sign in. `snyk auth` opens your browser. You can set `SNYK_TOKEN` instead:

   ```bash
   # Install the Snyk CLI
   npm install -g snyk

   # Authenticate (opens browser for login, or use SNYK_TOKEN)
   snyk auth

   # Verify it's working
   snyk whoami
   ```

3. In `.pre-commit-config.yaml`, remove the comment signs from the `snyk-iac` block:

   ```yaml
     - repo: https://github.com/agenticcodingops/auto-code-scanning
       rev: v3.1.7  # x-release-please-version
       hooks:
         # ... existing hooks ...
         # Uncomment below to enable Snyk IaC scanning
         - id: snyk-iac
           stages: [pre-push]
   ```

At push, the hook scans the Terraform folders with changes.

- If the tool is missing, the hook blocks with `snyk not found; scan incomplete`. `SCAN_ALLOW_TOOL_ERRORS=1` turns this into a warning: use that only for a
  test on your own computer.
- The hook looks for `SNYK_TOKEN` first, and then runs `snyk whoami`. If neither works, it gives a warning and lets the push
  through, so nothing is scanned.
- A wrong `SNYK_TOKEN` passes that first test. The scan itself then fails and blocks.

To ignore one issue, write a `.snyk` file in the root of your repository:

```yaml
# .snyk
version: v1.5.0
ignore:
  SNYK-CC-TF-63:
    - "*":
        reason: "Accepted risk: egress required for NAT gateway"
        expires: "YYYY-MM-DDT00:00:00.000Z"   # the last day that you accept the risk
```

To run Snyk on GitHub too, see [Workflow inputs and outputs](REUSABLE-WORKFLOWS.md#add-snyk).

## Hooks for application code
<a id="app-code-hooks"></a>

These hooks run when they are in the file of your runner and matching files change.
`languages.<name>.enabled` in `scan-config.yaml` does not turn them on or off. It chooses the languages that GitHub
scans with Semgrep (`csharp`, `typescript`), unless your workflow file has its own `languages:` line. It also
chooses the C# part of a scan on demand, and it tells the set-up check what to look for.

### semgrep-csharp

Scans staged `.cs` files with Semgrep and the rules `p/csharp` from its registry. Any finding blocks.

- Options: `--config <rules>`, `--metrics off`, `--json`, `--output <report>`.
- To use other rules, set `SEMGREP_RULESET_CSHARP`.
- On Windows it runs without WSL, with `PYTHONUTF8=1` and `SEMGREP_SEND_METRICS=off`.
- An error of the tool blocks, except for the [warnings](#semgrep-warnings) below.

### semgrep-typescript

Scans staged `.ts`, `.tsx`, `.js` and `.jsx` files with the rules `p/typescript`. To use other rules, set
`SEMGREP_RULESET_TYPESCRIPT`. Everything else is the same as in `semgrep-csharp`.

### Semgrep warnings

This section applies from version 3.2.0. In versions 3.0.0 to 3.1.7, every error in the report of Semgrep blocks the commit.
The message is `Incomplete scanner report` on Windows and `Invalid scanner report` on macOS and Linux.

From 3.2.0, both Semgrep hooks read the `errors` list of the report. These entries are only warnings when they name a file:
`PartialParsing`, `Syntax error` and `Internal matching error`. The hook names the file and the rule, and the message at the end says
that the scan may be partial or missing. Such a file may be scanned only in part, or not at all: one syntax error can
hide every finding in it. Semgrep often gives no rule for such an error. The hook then prints
`rule: not given by Semgrep`.

To block the commit on these errors, as v3.1.7 does, pass `--strict` to the hook. In `.pre-commit-config.yaml`:

```yaml
      - id: semgrep-csharp
        args: [--strict]
```

This has two limits. Semgrep then stops with a tool error, so the hook reports only that error, without a
finding, a file or a rule. And `SCAN_ALLOW_TOOL_ERRORS=1` turns the block off, also for a file that has findings.

Everything else still blocks:

- any finding, also next to a warning;
- any other error, such as `Timeout`, and an error that names no file;
- a report that is missing or cannot be read;
- exit code `1` without a finding;
- exit code `2` or higher from Semgrep, even if the report has only warnings. `SCAN_ALLOW_TOOL_ERRORS=1` lets this one
  through.

### Excluding staged files from Semgrep

This setting works from version 3.2.0. With v3.1.7 or older it has no effect: the hooks still scan the
file. Use it for generated files, for example EF Core migrations on which the rules take too long:

```yaml
languages:
  csharp:
    enabled: true
    semgrep_hook_exclude:
      - "**/Migrations/*.Designer.cs"
      - "**/*ModelSnapshot.cs"
```

`languages.csharp` is for `semgrep-csharp`, and `languages.typescript` for `semgrep-typescript`, JavaScript
included. Without the setting, every staged file is scanned.

| Part of a pattern | What it matches |
|---|---|
| `*` | Any characters inside one file or folder name, also none |
| `**` | As a whole part of the path: any number of folders, also none. At the end: everything below |
| Anything else | Itself. Upper and lower case are different, and `?`, `[` and `{` are not special |

- A pattern must match the whole path from the root of the repository, with `/` on every system. `*.g.cs` matches only in the
  root. For every folder, write `**/*.g.cs`.
- The name of a folder alone leaves out nothing. Write `generated/**`.
- One name can have at most three `*`, because more can make the comparison take minutes. A pattern with more blocks the
  hook, and the hook names it.
- The hook also blocks before it scans if a pattern is empty, starts with `!` or `/`, ends with `/`, has a backslash or a `.` or `..`
  part, or has `**` inside a name.
- For each file that it leaves out, the hook prints `NOT SCANNED: <file>`. If it leaves out every staged file, it reports `SKIPPED`,
  not `PASS`.
- The hook reads the staged or committed `scan-config.yaml`. A change that you did not stage has no effect. So one commit
  can add a file and leave it out: review a change to this list like code.

`.semgrepignore` does not work for these hooks. Semgrep ignores it for files that it gets by name, and many repositories already have
one, so using it here would silently stop scanning files. The scan on GitHub does not read
`semgrep_hook_exclude`; use `.semgrepignore` there.

### dotnet-format

Checks the format of staged `.cs` files with `dotnet format`, and does not change them.

- Options: `--verify-no-changes`, `--no-restore`, and `--include` for each staged file.
- It reads `solution` and `working_dir` from `languages.csharp.build` in `scan-config.yaml`, runs in `working_dir`, and
  checks only the staged files below it. If `solution` is empty, it uses the first `.slnx` or `.sln` file that it finds in
  that folder, up to three levels deep. If you have more than one solution, name the right one.
- If a file has the wrong format, it exits with 1. If it finds no solution, it gives a warning and exits with 0.

### dotnet-build

Builds your solution with the Roslyn analysers when the push changes a `.cs` or `.csproj` file. It builds the whole pushed solution,
and shows about the first 40 lines with errors and warnings.

- Options: `/p:AnalysisMode=AllEnabledByDefault`, `--nologo`.
- It finds the solution in the same way as `dotnet-format`, but blocks if there is none.
- An error of the build or the analysers blocks.

The build runs the code of your project, with your permissions and your environment variables. Use it only in a repository that you already trust. The
hook builds a copy of the pushed files, but that copy does not isolate your computer. The scan on GitHub is the
check that decides. See [Security model](SECURITY-MODEL.md#local-build-hooks-require-a-trusted-repository).

### eslint

Runs `eslint --fix` on staged TypeScript and JavaScript files. It corrects what it can on disk. An error that is left exits with 1:
correct it, stage the file and commit again. Lefthook stages the corrected files itself (`stage_fixed: true`).

- It needs ESLint 9 or newer, and `SCAN_ESLINT_BIN` and `SCAN_ESLINT_CONFIG` with paths outside your repository. If one is missing, the hook
  blocks. `SCAN_TRUST_REPO_CODE=1` lets it use the packages of a repository that you trust: see
  [Scan application code](APP-CODE-SCANNING.md#3-set-up-eslint-and-prettier).
- It runs in `languages.typescript.build.working_dir`. If that folder does not exist and you staged a matching file, the hook blocks.
- With `SCAN_TRUST_REPO_CODE=1`, it also blocks if it finds no ESLint. On macOS and Linux it also tries `npx --no-install`.
  On Windows it accepts any `npx` on `PATH`.
- `SCAN_ALLOW_TOOL_ERRORS=1` turns both of these blocks into warnings. It also relaxes other hooks, the secret checks
  included.
- Write `working_dir` as Git writes the path: `web`, or `.` for the root. If the folder exists but you write it in another way, such
  as `./web`, a blank value or other upper and lower case, the hook selects no file. It then gives a warning and exits with 0.
- From version 3.2.0, a warning names the staged files that no part of your ESLint settings covers. They do not
  block the commit.

### prettier

Runs `prettier --write --ignore-unknown` on staged `.ts`, `.tsx`, `.js`, `.jsx`, `.json`, `.css`, `.scss` and `.md` files.

- It needs `SCAN_PRETTIER_BIN` and `SCAN_PRETTIER_CONFIG` with paths outside your repository, unless you set
  `SCAN_TRUST_REPO_CODE=1`.
- The rules for `working_dir` are the same as for `eslint`. So a wrong folder also blocks a commit with only
  Markdown or JSON.
- Lefthook stages the changed files itself. With pre-commit, a changed file stops the commit: stage it and commit again.
- An error of Prettier, such as a syntax error in a file, exits with 1.

### sqlfluff

Checks staged `.sql` files with `sqlfluff lint`. Any issue blocks. An error of the tool blocks by default.

- With a `.sqlfluff` file in the root, it uses your settings. Without one, it uses `--dialect ansi`.
- It reads the files on disk with your own settings, ignore files, macros and templates, once for all staged SQL
  files. It checks style and not security, so it does not use a copy of the staged files.
- It ignores the `args` field in `scan-config.yaml`. It passes on arguments that you give to the hook itself.

## Exit codes
<a id="exit-code-contract"></a>

| Code | What it means | What Git does |
|-----------|---------|----------|
| `0` | No findings | Continues |
| `1` | Findings, or the hook could not prepare the scan: wrong input from Git, wrong settings, a file type that is not safe, or a missing policy file | Stops |
| `2` or higher from a scanner | The tool failed or could not read a file. At push, the hook turns this into `1` | Stops |

An unfinished scan also stops the commit or the push. There are exceptions. `trivy-secrets`
gives a warning and skips a staged file that it cannot copy, so the commit can pass without a check of that file. From version 3.2.0, some
errors of Semgrep in a file are [only warnings](#semgrep-warnings) too. `snyk-iac` without a sign-in and `dotnet-format` without a solution also give only a
warning, and check nothing. The hooks [`eslint`](#eslint) and [`prettier`](#prettier) can skip
files with a warning. `SCAN_ALLOW_TOOL_ERRORS=1` turns some failures of local tools into warnings, where the hook
allows it. It never skips the input from Git, the form of the settings, the safety of the files or the required policy. It
has no effect on GitHub.

A hook prints one of these results:

```text
[trivy-iac-critical] Scanning... (12 files in 3 directories)
[trivy-iac-critical] PASS: No findings above threshold
```

```text
[trivy-iac-critical] Scanning... (12 files in 3 directories)
[trivy-iac-critical] FAIL: 2 findings (2 critical, 0 high, 0 medium, 0 low)
```

```text
[trivy-iac-critical] ERROR: Tool error (exit code 127); scan incomplete
```

## The report file
<a id="json-output"></a>

Most scans write a JSON report to `.scanning/last-scan.json`. Each hook replaces the file, so it holds the report of the last hook, not
a sum of all. `schemas/last-scan.schema.json` describes the format, but its list of tools has only `sqlfluff` from the hooks for
application code.

- The report of a hook has only the numbers in `summary`. Its list `findings` is empty, also when the hook found something, except for `gitleaks`. For the rule and the
  place of each finding, read the text on the screen. On macOS and Linux, the Trivy, Checkov, TFLint and Snyk hooks need `jq` to show them. For Trivy and
  Checkov, this command lists what the push checks look at: `python scripts/scan.py . --severity CRITICAL,HIGH,MEDIUM,LOW --skip-baseline --skip-suppressions`.
- A hook with nothing to scan can pass without a report. `checkov`, `tflint` and `dotnet-build` do this when no matching file
  changed. An unfinished scan can also block without a report.
- The report of a Semgrep hook that passed has no warnings and no list of files that were left out. So
  `total_findings: 0` does not prove that every staged file was scanned completely. Only the text on the screen says so.
- At push, the hook clears the old report before each new scan. If the new scan gives no report, there is none.
- If several hooks write at the same time, each one replaces the whole file and tries again a few times. If it still cannot write, the hook blocks and the old
  report stays.

## Settings

| Variable | For | What it does |
|----------|-------|---------|
| `SCAN_ALLOW_TOOL_ERRORS` | Most hooks | `1` turns some tool failures into warnings: see [Exit codes](#exit-codes) |
| `SEMGREP_RULESET_CSHARP` | `semgrep-csharp` | Other rules in place of `p/csharp` |
| `SEMGREP_RULESET_TYPESCRIPT` | `semgrep-typescript` | Other rules in place of `p/typescript` |
| `SCAN_TFLINT_CONFIG`, `SCAN_TFLINT_PLUGIN_DIR` | `tflint` | Paths outside the repository |
| `SCAN_ESLINT_BIN`, `SCAN_ESLINT_CONFIG` | `eslint` | Paths outside the repository |
| `SCAN_PRETTIER_BIN`, `SCAN_PRETTIER_CONFIG` | `prettier` | Paths outside the repository |
| `SCAN_TRUST_REPO_CODE` | `eslint`, `prettier` | `1` allows the packages and settings of a repository that you trust |

The dispatcher sets `SCAN_HOOK_ID` (the name of the hook) for each hook. It also sets `SCAN_CONFIG_DIR` to `.scanning/configs`, unless you have set it.

The hooks for Claude Code have settings of their own: see [Check edits in Claude Code](../templates/claude/README.md#settings).

### Where each hook finds its settings file

- Trivy for Terraform and Gitleaks read their file in `.scanning/configs/`. Without it, they use the defaults of the tool.
- Checkov reads `.scanning/configs/.checkov.yaml`. At push, that file must be in the pushed commit.
- TFLint reads only the file in `SCAN_TFLINT_CONFIG`.
- ESLint and Prettier read files outside the repository, unless `SCAN_TRUST_REPO_CODE=1` is set.

### Settings that Checkov accepts

The local hooks accept these Checkov settings: `framework`, `skip-framework`, `skip-check`, `skip-path`, `deep-analysis`,
`evaluate-variables`, `quiet`, `compact`, `skip-download`, `download-external-modules` (only `false`) and the standard
`output` formats.

The hook itself decides the output format and the place of the report. It accepts and drops a text value for `output-file-path`, which
older set-up releases wrote. It refuses unknown keys, extensions, module downloads and extra arguments before
Checkov starts. It always gives Checkov its settings file, so Checkov cannot find another one by itself.

`scripts/scan.py --policy-root` reads `.scanning/configs/.checkov.yaml` from the folder that you name, and ignores the one in your
repository. If that folder has no such file, it uses the same safe defaults.

### Change the hooks in pre-commit
<a id="overriding-hook-configuration"></a>

With pre-commit, you choose the hooks and when they run in `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/agenticcodingops/auto-code-scanning
    rev: v3.1.7    # always pin to a release tag, never @main  x-release-please-version
    hooks:
      - id: trivy-iac-critical
        stages: [pre-commit]        # CRITICAL findings, at commit
      - id: trivy-iac-full
        stages: [pre-push]          # All severities, at push
```

Some settings work differently from other pre-commit hooks:

- `files` and `exclude` do not limit what a hook of this platform scans. For a commit hook, they decide only whether
  it starts: if no staged file is left, pre-commit skips the hook. After the start, each hook selects its own files. Push hooks
  ignore both. To skip a folder in Checkov, use `skip-path` in `.scanning/configs/.checkov.yaml`.
- Only `trivy-iac-full`, `checkov`, `checkov-strict`, `tflint`, `snyk-iac` and `dotnet-build` scan the pushed commits.
  If you move another hook to `pre-push`, it still does not.
- The Checkov and TFLint hooks refuse extra `args`. Change their settings files instead.

### Change the hooks in Lefthook

With Lefthook, change your copy of `lefthook.yml`, for example `glob` or `stage_fixed`. Set-up replaces this file each time it runs, without asking. Commit your changes
first, and put them back after each run. Most hooks for application code
take their settings from `languages.*.build.*` in `scan-config.yaml`, not from arguments.

## What the hooks need

- Bash 4.4 or later for the hooks on macOS and Linux. The Bash that comes with macOS is too old: run `brew install bash`, and check that
  the new one is first on `PATH`.
- Python 3.11 or newer, with PyYAML and `jsonschema`. To test it, run `python -E -P -c "import yaml"`. The hooks skip Python 3.8 to 3.10
  and an installation that does not work. They start Python with `-E -P`, so that no file in your repository and no
  Python variable can change what it loads.
- pre-commit 3.2.0 or newer, if you use pre-commit. The templates pin `pre-commit-hooks` to v6.0.0, which needs
  Python 3.9+, and `pre-commit-terraform` to v1.110.0.
- terraform-docs 0.12.0 or newer, if you use `terraform_docs`. It is in the strict, AWS, Azure and GCP templates for pre-commit.
  `pre-commit-terraform` dropped older versions in
  [v1.95.0](https://github.com/antonbabenko/pre-commit-terraform/releases/tag/v1.95.0).

Every tool must be outside your repository. The hooks check the path of each program and the file that it really points to, before they
start it. They refuse a program inside the repository, and one that they cannot check, even with `SCAN_ALLOW_TOOL_ERRORS=1`. A
virtual environment outside the repository works. Functions and aliases of your shell have no effect.

On Windows, the hooks can also use the `py` launcher. They take `Scripts/python.exe` of the active `VIRTUAL_ENV`, or the one default
in the list of `py -0p`. They refuse a Python inside the repository, and a list where the default is not clear.

## How the hooks read your files

### At commit

Semgrep and Trivy read a temporary copy of what you staged, with the settings files that Git tracks. A change that you did not stage
does not count. The hook deletes the copy after the scan.

If a Semgrep hook or `trivy-iac-critical` cannot make the copy, it blocks with a message such as
`Python is required for index snapshots`. If Git cannot read a staged file, for example after a merge conflict, the message has the reason
from Git. `trivy-secrets` makes its copy in another way: it gives a warning, skips the file that it cannot read and scans the others, so
the commit can pass.

For Terraform, the copy has all `.tf`, `.tf.json` and `.tfvars` files of the same folder, so Trivy can find
the values of variables and locals. `terraform.tfvars` and `*.auto.tfvars` count as they do in Terraform, in the order of their names.
Other variable files need `--tf-vars`. The hook reports findings only in the files that you changed. Folders below and other files
are not in the copy. A report that is not valid, or that does not say clearly which file it is about, blocks.

If you keep your own Semgrep rules in the repository, the hook uses the staged version. A link to a rule in the repository uses the
staged rule, and fails if you did not stage it. The hook blocks on a rule that is itself a staged symbolic link, and on a
symbolic link among the Terraform files that it needs.

ESLint, the formatters and SQLFluff read the files on disk.

### At push

The push hooks read the lines that Git sends, and scan a copy of the pushed commits. What is on disk or staged has no effect. The settings also
come from the pushed commits, except those outside the repository.

- For a branch that is on the server, the hook compares the old commit there with the new one.
- For a new branch, it compares with the point where the branch left the default branch of that server.
- If it finds no such point, it uses the commits that no branch of that server has yet. If the server is not known or
  not clear, it scans every commit that it can reach. What other servers have never counts.
- Deleted branches and deleted files are not scanned.

Checkov, Trivy and Snyk get only the changed files and the settings files. TFLint gets all the pushed files, but reports
findings only in changed ones. The .NET build gets all the pushed files. Changes to `.tf` and `.tf.json` files both start the
Terraform hooks.

A changed file that is a symbolic link or a submodule blocks. For TFLint and the .NET build, any symbolic link or submodule in the
repository blocks, also when it did not change.

File names with spaces, quotes, line breaks and other characters are safe on every system.

## When you upgrade the hooks

Upgrade the file of your runner and the copied files together. In particular, copy the whole `hooks/lib` folder.
[Upgrade to a newer release](UPGRADING.md) has the steps. Check these points first:

- `semgrep-csharp`, `semgrep-typescript` and `trivy-iac-critical` need Python 3.11 or newer. Older releases did not need it for
  every hook.
- `eslint` and `prettier` block on a `working_dir` that does not exist, and on a missing tool with
  `SCAN_TRUST_REPO_CODE=1`. Earlier releases let the commit through.
- Tool failures block. Earlier releases gave only a warning.
- The change of `pre-commit-terraform` from v1.88.0 to v1.110.0 changes how terraform-docs writes its output and its
  markers, and which OpenTofu, test and JSON files match. If you have your own terraform-docs settings, read the
  [release notes](https://github.com/antonbabenko/pre-commit-terraform/compare/v1.88.0...v1.110.0). The shipped templates need no
  change.
- A runner file from an older release needs [the change for push hooks](CONSUMER-MIGRATION.md#push-object-and-staged-config-validation-migration).

## Speed
<a id="performance-targets"></a>

The targets are 5 seconds for each hook, 10 seconds for all commit hooks and 60 seconds for all push hooks. The hooks do not enforce
them: a slow hook is not stopped. Lefthook runs the commit hooks at the same time.

## Next step

If a hook is slow, [Make slow checks faster](PERFORMANCE-OPTIMIZATION.md) shows how to measure it.
