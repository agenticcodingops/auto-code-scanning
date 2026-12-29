# How it works

1. **Person decides:** choose the repository languages, cloud provider, tier and either Lefthook or pre-commit ([tier and runner](../SETUP-GUIDE.md#1-choose-a-tier-a-runner-and-your-languages), [languages and cloud provider](../SETUP-GUIDE.md#languages)).
2. The setup program renders `scan-config.yaml`, copies the selected runner configuration, vendors hooks, schemas and scripts, copies caller workflows, and runs verification when `pwsh` is installed ([Scan on your own computer](../QUICK-START-5MIN.md#4-commit-your-work-then-run-set-up)).
3. **Person approves:** adopt policy and local files first, then merge the caller workflows in a second pull request because CI reads policy from the base branch ([Terraform example](../../examples/terraform-repo/README.md#add-the-files-in-two-pull-requests)).
4. Lefthook or pre-commit calls `hooks/dispatcher.sh`; the dispatcher reads `local_hooks_enabled`, selects the operating-system implementation and runs staged-file checks at commit or exact pushed-commit checks at push ([How it fits together](../ARCHITECTURE.md#on-your-computer), [README](../../README.md#when-the-checks-run)).
5. Claude Code `PostToolUse` hooks scan an edited file, while the `Stop` hook performs a final scan before the agent says it is done ([Check edits in Claude Code](../../templates/claude/README.md#how-it-works)).
6. Thin caller workflows invoke the pinned `reusable-scan.yml` for Terraform and `code-security-scan.yml` for application code and secrets ([Workflow inputs and outputs](../REUSABLE-WORKFLOWS.md)).
7. The Terraform workflow runs setup, Trivy, Checkov, TFLint and optional Snyk jobs, then aggregates results, uploads SARIF, comments on the pull request and records metrics ([workflow](../../.github/workflows/reusable-scan.yml)).
8. The application workflow detects enabled languages from trusted base policy, runs Semgrep by language and runs a Trivy secret scan ([workflow](../../.github/workflows/code-security-scan.yml)).
9. **Person decides:** review findings, approve any suppression through the registry, and make the named CI checks required in branch protection ([Approve an exception](../SUPPRESSION-GOVERNANCE.md), [Look after the set-up](../consumer-repo-setup-guide.md#branch-protection)).
10. **Person decides and approves:** enable the optional fix loop in base-branch policy, define allowed and gated paths and a build command, configure its credentials, add the `ai-autofix` label, and provide a trusted review ([fix-loop steps](../FIX-LOOP.md)).
11. The fix loop reads trusted base configuration, lets a read-only analysis job produce a patch, scans the patch, verifies it without secrets, and lets a separate job gate, scan and push the vetted tree ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
12. **Person decides:** if `fix_loop.enabled` is `true` and a gate, cap, scan or build fails, the workflow applies the human-review label (`needs-human-review` by default, set by `fix_loop.human_review_label`) and a person resolves the pull request ([fix-loop operations](../FIX-LOOP.md#5-operating-the-loop)).

## Diagrams in SDLC order

The diagrams below follow the lifecycle stages covered by this repository, **Build** then **Test**, first for the checks and then for the fix loop ([README](../../README.md#when-the-checks-run), [fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).

### The checks on every edit, commit, push, and pull request
<a id="layer-a-scanning-on-every-edit-commit-push-and-pull-request"></a>

```mermaid
flowchart LR
    cfg[["scan-config.yaml<br/>languages, toggles & policy"]]
    subgraph build["Build (before a change leaves the machine)"]
        direction TB
        edit["AI agent edits a file<br/>PostToolUse + Stop hooks"]
        commit["git commit<br/>pre-commit hooks (staged files)"]
        push["git push<br/>pre-push hooks (pushed commits)"]
        edit --> commit --> push
    end
    subgraph test["Test (authoritative CI gate)"]
        direction TB
        pr["Pull request or push"]
        ci["reusable-scan.yml (Terraform / IaC)<br/>code-security-scan.yml (C# / TS / secrets)"]
        gate["Trusted base policy, SARIF upload, pass/fail gate<br/>Terraform only: suppressions, baseline and PR comment"]
        pr --> ci --> gate
    end
    push --> pr
    cfg -.-> build
    cfg -.-> test
```

### The fix loop, opt-in
<a id="layer-b-opt-in-ai-fix-loop"></a>

```mermaid
flowchart LR
    subgraph build["Build (opt-in & patch proposal)"]
        direction TB
        optin["Maintainer enables fix_loop, then a trusted review on a PR<br/>labelled ai-autofix, or a manual dispatch, starts the run"]
        cfg["config job<br/>reads fix_loop from the PR base<br/>(the default branch on manual dispatch)"]
        an["analyze job (read-only)<br/>proposes patch + scans patch for secrets"]
        optin --> cfg --> an
    end
    subgraph test["Test (unsecretized verify & gated push)"]
        direction TB
        ver["verify job (no secrets, no cache)<br/>runs base build_verify_cmd if set"]
        app["apply-and-push job (no PR code)<br/>path gate + tree secret scan + AUTOFIX_TOKEN push"]
        human["flag-human-review<br/>adds needs-human-review label"]
        cigate["PR CI checks re-run"]
        ver --> app --> cigate
        an -.->|"cap / gate / failure"| human
        ver -.->|"build failure"| human
        app -.->|"gate / secret / race"| human
    end
    an --> ver
```
