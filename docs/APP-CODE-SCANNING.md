# Scan application code

You can scan C#, TypeScript, JavaScript and SQL, in the same repository as Terraform or without it. This page
says what is checked, how to turn a language on, and how to tell the checks where your project is.

You need a repository where the checks are set up: [Scan on your own computer](QUICK-START-5MIN.md) for the local
checks, or [Add one file](../README.md#start-here-add-one-file) for the pull request check. If you use only the pull
request check, read steps 1 and 4.

| Code | When you commit | When you push | On the pull request |
|---|---|---|---|
| C# | Semgrep, and the .NET format check | A .NET build with analysers | Semgrep |
| TypeScript, JavaScript | Semgrep, ESLint, Prettier | Nothing | Semgrep |
| SQL | SQLFluff | Nothing | Nothing |
| Any file | A secret scan with Trivy and Gitleaks | Nothing | A secret scan with Trivy |

This table is for Lefthook, the default runner. The pre-commit templates are for Terraform: add the hooks for
application code yourself, from [Local checks, one by one](HOOK-REFERENCE.md#app-code-hooks).

## 1. Turn a language on

The settings are in `scan-config.yaml`:

```yaml
languages:
  csharp:
    enabled: true
    build:
      solution: "App.slnx"       # relative to working_dir; "" => auto-detect first .sln/.slnx match
      working_dir: "api"         # run dotnet from here
  typescript:
    enabled: true
    build: { working_dir: "mobile" }      # monorepo subdir with package.json
  sql:
    enabled: true                # read only by setup verification; CI has no SQL scan
```

`enabled` turns on the Semgrep scan on GitHub for `csharp` and `typescript`, and the C# part of a scan on demand. It
does not turn a local hook on or off. A local hook runs when it is in the file of your runner and you stage a file of its type.

For a new settings file, `setup-scan-fix.py --languages csharp,typescript,sql` writes the
languages that you name. An existing `scan-config.yaml` stays as it is: edit its languages and `build` settings
yourself. Review what you would lose before you use `--force`, which replaces the whole file. Each run of set-up also
[replaces other files](SETUP-GUIDE.md#5-commit-your-work-then-run-set-up), such as `lefthook.yml` and your workflow files, so commit your work first.

If the scan on GitHub finds out your languages from `scan-config.yaml`, merge the change that turns a language on first. Then add code
in that language. A pull request that does both does not get a scan of the new language, because the
scan reads the settings from the base branch.

SQL has no scan on GitHub. `sql` is also not a value for the `languages` setting of the workflow.

## 2. Tell the checks where your project is

The .NET hooks read the solution and the folder from `languages.csharp.build`:

- `working_dir` is the folder where `dotnet` runs. The format check looks only at staged files below it, which
  helps in a repository with several projects.
- `solution` is relative to `working_dir`. If it is empty, the hooks use the first `.slnx` or `.sln` file that they find
  in that folder, up to three levels deep. If you have more than one solution, name the right one.

If there is no solution, the format check gives a warning and lets the commit through. The build at push blocks.

For TypeScript and JavaScript, set `languages.typescript.build.working_dir` to the folder with your `package.json`.

## 3. Set up ESLint and Prettier

ESLint and Prettier can run code from their settings and plug-ins. So the hooks use only tools and settings from outside your
repository. Install ESLint 9 or newer and Prettier, with their parsers and plug-ins, as in
[Complete set-up, step 4](SETUP-GUIDE.md#4-add-the-settings-files-outside-your-repository), and set these four variables
to absolute paths outside the repository:

- `SCAN_ESLINT_BIN` and `SCAN_ESLINT_CONFIG`
- `SCAN_PRETTIER_BIN` and `SCAN_PRETTIER_CONFIG`

If one of them is missing, the hook blocks. ESLint does not read an ESLint file in your repository. Prettier
uses the outside settings, but it can also read `.editorconfig` in your repository for options that those settings do not
set.

Lefthook also runs Prettier on JSON and Markdown, in a repository with only Terraform too. Keep the ignore rule for
`schemas` from the set-up guide, so that the copied schemas stay the same as in the release.

When you stage a matching file, both hooks block if `languages.typescript.build.working_dir` is not an existing folder. With
`SCAN_ALLOW_TOOL_ERRORS=1` they only give a warning, and your files are not checked.
Releases before 3.1.4 let the commit through. Correct the folder before you upgrade. The rules for the path are in
[Local checks, one by one](HOOK-REFERENCE.md#eslint).

### Use the tools from your repository

If you own the repository and trust its code, its settings and its packages, `SCAN_TRUST_REPO_CODE=1` lets the two
hooks use the packages and settings in the repository. Never set it for a repository that you do not
trust. It does not change the rules for the other scanners.

In this mode, Prettier runs from `working_dir` and does not read the ignore file outside the repository. If that folder holds the
copied schemas, add `**/schemas/**` to `.prettierignore` there. The hooks look for the tool in `node_modules/.bin` of
`working_dir`, then on your `PATH`, and then through `npx`. They block only if they find none of them. With
`SCAN_ALLOW_TOOL_ERRORS=1` a hook only gives a warning, and your files are not checked.
See also [the notes for older releases](CONSUMER-MIGRATION.md#trusted-execution-and-output-migration).

## 4. Add the workflow file

`templates/workflows/code-security-scan.yml` is the shipped file. Set-up copies it to
`.github/workflows/code-security-scan.yml`. Its main part is:

```yaml
jobs:
  code-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/code-security-scan.yml@v3.2.0 # x-release-please-version
    with: { category-prefix: "scan-", fail-on-findings: true }   # languages auto-detected
    permissions: { contents: read, actions: read, security-events: write, pull-requests: write }
```

The workflow reads the languages from `scan-config.yaml`, runs Semgrep once for each language, and runs a secret scan. To
name the languages in the workflow file instead, add `languages: csharp,typescript`. The workflow then ignores
`languages.<name>.enabled`, so a language that you leave out of this line is not scanned. If you turn on another language later,
add it to this line too, or remove the line.

- Pin the full commit SHA in place of the tag, as in [Choose and pin a version](VERSION-PINNING.md#pin-the-commit-a-release-tag-points-to).
- If you copied this file from release 2.3.1 or earlier, it says `@v2.0.0`. Change that to the current release.
- `actions: read` is needed in every case, also in a public repository, in a shared workflow between yours and ours,
  and with `upload-sarif: false`. In a private repository, an upload without it fails with
  `Resource not accessible by integration`.

Each result goes to code scanning under its own category, such as `scan-semgrep-csharp`,
`scan-semgrep-typescript` and `scan-trivy-secrets`. The first part comes from `category-prefix`. The categories
must be different, because GitHub rejects two uploads from the same tool with the same category.

## 5. Use your own Semgrep rules

To use your own rules on your computer, set `SEMGREP_RULESET_CSHARP` or `SEMGREP_RULESET_TYPESCRIPT` to a file or
to a set of rules in the Semgrep registry. The scan on GitHub does not read these variables.

## 6. Leave out generated files

From version 3.2.0, `languages.<name>.semgrep_hook_exclude` in `scan-config.yaml` keeps generated files out of the
local Semgrep hooks. See [the setting and its rules](HOOK-REFERENCE.md#excluding-staged-files-from-semgrep). With v3.1.7 or
older, the setting has no effect.

## What each hook does

| Hook | What it runs | When | Notes |
|---|---|---|---|
| `semgrep-csharp` | `semgrep --config p/csharp` | Commit | Any finding blocks |
| `semgrep-typescript` | `semgrep --config p/typescript` | Commit | Any finding blocks |
| `dotnet-format` | `dotnet format <solution> --verify-no-changes` | Commit | Uses `solution` and `working_dir` |
| `dotnet-build` | `dotnet build <solution> /p:AnalysisMode=AllEnabledByDefault` | Push | Runs the Roslyn analysers; slower |
| `eslint` | `eslint --fix` | Commit | Blocks on the errors that it cannot correct. Lefthook stages the corrected files |
| `prettier` | `prettier --write` | Commit | Formats the files. Lefthook stages them |
| `sqlfluff` | `sqlfluff lint` | Commit | Uses the dialect in `.sqlfluff` in the root, or ANSI without that file |
| `validate-scan-config` | Compares `scan-config.yaml` with its schema | Commit | Only when you stage that file |

Semgrep reads what you staged. ESLint, Prettier, the .NET format check and SQLFluff read the files on disk. SQLFluff also uses your
own settings, macros and templates. The .NET build reads the commits that you push.

A hook ends with 0 when it passes, 1 when it has findings, and 2 or more when a tool failed. An unfinished scan
blocks, but from version 3.2.0 some errors of Semgrep in a file are [only warnings](HOOK-REFERENCE.md#semgrep-warnings). `SCAN_ALLOW_TOOL_ERRORS=1` lets some failures of local tools through. It does not
skip the copy of the staged files, the policy checks or a wrong settings file.

On Windows, Semgrep runs without WSL, and the hooks set `PYTHONUTF8=1` so that the text of the console cannot break a scan.

## Next step

Stage a change in each language that you use, and follow
[Test your set-up](TESTING-GUIDE-CONSUMING-REPO.md#5-test-application-code).
