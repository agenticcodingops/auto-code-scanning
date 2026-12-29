# How it fits together

This page is for people who want to know how the parts work, for example before a review or a change. You do not need it to use the checks.
[Workflow inputs and outputs](REUSABLE-WORKFLOWS.md) and [Local checks, one by one](HOOK-REFERENCE.md) have the details of each part.

## Four places where checks run

<p align="center">
  <img src="images/checkpoints.svg" width="520" alt="Four checkpoints from top to bottom. On your machine, optional and set up later: when Claude Code edits a file, it is checked for secrets and against C# and TypeScript rules, and Claude Code gets the finding. At git commit: secrets, critical Terraform issues, C#, TypeScript and SQL, and a finding blocks the commit. At git push: Terraform with Checkov and TFLint, and a .NET build, and a finding blocks the push. On GitHub, after you add one file, marked Start here: a pull request is scanned for Terraform, or for C# and TypeScript, with a secret scan in both cases, and a blocking finding fails the check. You decide: make the check required, and a failed check stops the merge.">
</p>

| Place | When | If it misses something |
|---|---|---|
| Claude Code hooks (optional) | After each edit of an agent | The commit hooks can still find it |
| Commit hooks | `git commit` | The push hooks can still find it |
| Push hooks | `git push` | The scan on GitHub can still find it |
| Scan on GitHub | A pull request, or a push to the main branch | It blocks the merge only for what it finds, and only if you made the check required |

The four places do not all run the same checks. For example, only the push hooks build C#, and only the commit hooks check SQL. Local checks save time, and
people can skip them. The scan on GitHub decides.

## One settings file

`scan-config.yaml` in the root of your repository has the settings of your project. The commit hook `validate-scan-config` compares it with
`schemas/scan-config.schema.json`.

| Setting | Who reads it | What it does |
|---|---|---|
| `global.local_hooks_enabled` | The local hooks | `false` pauses the local scans. The scan on GitHub and the fix loop go on. See [Pause the local checks](LOCAL-HOOKS-TOGGLE.md) |
| `languages.<name>.enabled` | The scan on GitHub, the set-up check and the C# scan on demand | Chooses the languages for Semgrep on GitHub, unless the workflow file names them in its `languages` input. It does not turn a local hook on or off |
| `languages.<name>.build` | The .NET, ESLint and Prettier hooks | Says where your project is. `solution` is relative to `working_dir` |
| `ci.sarif.category_prefix` | The application code scan on GitHub | The first part of the names in code scanning, but only if the workflow file does not set `languages`. If it does, its input `category-prefix` decides. The Terraform scan has fixed names |
| `suppressions.file` | The Terraform scan on GitHub, `scan.py` and the check of that file | Where your exceptions file is. The application code scan does not read it |
| `fix_loop` | The fix loop | See [Let an agent propose a fix](FIX-LOOP.md#all-settings) |

This file does not say which hooks run, or what they block on. The file of your runner chooses the hooks, each hook has its own fixed limit, and the inputs of the
workflow decide the rest on GitHub.

## On your computer

Lefthook or pre-commit starts one script for every hook, `hooks/dispatcher.sh`. So one hook does the same check with both runners. Two things differ:

- Which hooks run. Lefthook has one list for every tier. With pre-commit, the tier decides, and the templates have no hooks for
  application code: see [What each tier blocks](TIER-UPGRADE-GUIDE.md#what-each-tier-blocks).
- What happens after a formatter changes a file. Lefthook stages the file. With pre-commit, the commit stops until you stage the file
  and commit again.

```mermaid
flowchart TB
    git["git commit or git push"] --> runner["Lefthook or pre-commit"]
    runner --> disp["hooks/dispatcher.sh"]
    disp --> off{"local_hooks_enabled: false?"}
    off -->|"yes"| skip["Prints a message and passes"]
    off -->|"no"| os{"Which system?"}
    os -->|"Windows"| ps["The .ps1 version of the hook"]
    os -->|"macOS or Linux"| sh["The .sh version of the hook"]
    ps --> scan["Runs the tool and reads its report"]
    sh --> scan
    scan -->|"clean"| ok["Passes"]
    scan -->|"a finding at its limit, or an unfinished scan"| block["Blocks"]
```

- Every hook has two versions, `.sh` and `.ps1`. Windows uses `pwsh` if it is installed, and Windows PowerShell if not. Shared functions are in `hooks/lib/`.
- An unfinished scan blocks: a missing tool, a failed tool, an unsafe path, wrong settings or a report that is not valid.
  `SCAN_ALLOW_TOOL_ERRORS=1` turns only some tool failures into warnings. From version 3.2.0, the Semgrep hooks give a warning, not a block, for
  [some errors](HOOK-REFERENCE.md#semgrep-warnings).
- File names with spaces or line breaks are safe. The hooks get the names from Git with a separator that no file name can contain.

## On GitHub

You add a small workflow file that calls a shared workflow of this platform. There are two shared workflows for scans.

### Terraform

`reusable-scan.yml` runs the scanners side by side, and one job puts the results together:

```mermaid
flowchart TB
    setup["Setup Scanning Tools: gets the settings for your cloud"]
    setup --> trivy["Trivy IaC Scan"]
    setup --> checkov["Checkov Policy Scan"]
    setup --> tflint["TFLint Scan"]
    setup --> snyk["Snyk (optional)"]
    trivy --> agg["Aggregate Results: puts results together, applies exceptions and baseline"]
    checkov --> agg
    tflint --> agg
    snyk --> agg
    agg --> comment["Comment, code scanning and numbers"]
    agg --> gate{"A CRITICAL or HIGH finding, or a failed scanner?"}
    gate -->|"yes"| red["The check fails"]
    gate -->|"no"| green["The check passes"]
```

MEDIUM and LOW findings are only reported.

### Application code

`code-security-scan.yml` first finds the languages, from its `languages` input or from `scan-config.yaml` on the base branch. Then it runs one
Semgrep job for each language and one job that looks for secrets.

### Names in code scanning

Each tool uploads its results under a category of its own, for example `scan-semgrep-csharp`, `scan-trivy-secrets` or `trivy-iac`. This is necessary. GitHub refuses
several uploads of one run with the same tool and category, and a later upload for the same commit replaces an earlier one.

### Exceptions

The Terraform scan reads the exceptions file and the baseline from the base branch, and leaves those findings out. Each exception has a last day. See
[Approve an exception](SUPPRESSION-GOVERNANCE.md) and [Severity levels](SEVERITY-MAPPING.md).

## The fix loop

The optional workflow `autonomous-fix.yml` lets an agent propose a fix on a pull request, in separate jobs with different rights. See
[Let an agent propose a fix](FIX-LOOP.md) and [Security model](SECURITY-MODEL.md).

## What you copy and what you call

```mermaid
flowchart TB
    subgraph platform["This platform, one release"]
        workflows["Shared workflows"]
        shipped["hooks, scripts, schemas and settings for each cloud"]
    end
    subgraph yours["Your repository"]
        callers["Your workflow files"]
        copies["The copied files"]
        settings["scan-config.yaml and the file of your runner"]
    end
    workflows -->|"called by commit SHA"| callers
    shipped -->|"copied by set-up"| copies
    settings --> callers
    settings --> copies
```

- You call the shared workflows: `uses: …@<commit SHA>`. GitHub gets them for each run.
- You copy `hooks/`, `scripts/` and `schemas/`, so that Git does not download them for each commit. The scanners can still need a network: Semgrep gets its
  rules from its registry, and TFLint downloads its plugins at the first run. The Trivy hooks use the checks inside the Trivy program. The copies must be exactly those of the release that your workflow files
  name. So an upgrade always moves both: see [Upgrade to a newer release](UPGRADING.md).
- Pin the commit SHA, with the release in a comment. Never use `@main`. A tag can be moved to another commit; a SHA cannot. See
  [Choose and pin a version](VERSION-PINNING.md).

A shared workflow cannot have more permissions than the job that calls it. The shipped workflow files already grant what is needed:

| Permission | Terraform scan | Application code scan | Fix loop |
|---|---|---|---|
| `contents: read` | Yes | Yes | Yes |
| `actions: read` | Yes | Yes | Yes |
| `security-events: write` | Yes | Yes | No |
| `pull-requests: write` | Yes | No | Yes |
| `issues: write` | No | No | Yes |

## If something fails

| What happens | What the platform does |
|---|---|
| A tool is missing | Blocks, because the scan is not complete |
| A download on GitHub fails for a moment | Tries again |
| A finding at or above the limit of the check | Blocks, or fails the check |
| `snyk-iac` is on, but you are not signed in | Gives a warning and skips the scan. A missing Snyk tool blocks |
| `scan-config.yaml` is wrong, or a tool to check it is missing | The commit hook blocks. `SCAN_ALLOW_TOOL_ERRORS=1` helps only with a missing tool |
| The fix loop gets a patch that is wrong, or that touches a protected path | Refuses it, and adds the label `needs-human-review` |
| `local_hooks_enabled: false` | Skips the local scans, but still checks `scan-config.yaml`. With pre-commit, it skips [only the push checks](LOCAL-HOOKS-TOGGLE.md). A push reads the setting from the pushed commit. The scan on GitHub goes on |

## Folders

| Path | What is in it |
|---|---|
| `scan-config.yaml` | The settings of this repository itself, and an example for yours |
| `schemas/` | The formats of the settings file and the reports |
| `hooks/` | The dispatcher, and two scripts for each hook. `hooks/lib/` has the shared functions |
| `.github/workflows/` | `reusable-scan.yml`, `code-security-scan.yml` and `autonomous-fix.yml`, and the tests of this repository |
| `scripts/` | Set-up, scans on demand, the path check of the fix loop and the checks of the settings files |
| `templates/` | The files that set-up copies: settings for each tier, the files of the runners, the Claude Code hooks and the workflow files |
| `configs/` | The scanner settings for `aws`, `azure` and `gcp`, and shared ones in `common` |

The [changelog](../CHANGELOG.md) says what changed in each release.

## Next step

[Security model](SECURITY-MODEL.md) says what the optional fix loop can do, and what stops it.
