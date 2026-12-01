# How it works

1. **Person decides:** choose the repository languages, cloud provider, tier and either Lefthook or pre-commit ([tier and runner](../SETUP-GUIDE.md#2-choose-a-tier-and-runner), [languages and cloud provider](../SETUP-GUIDE.md#3-choose-languages-and-repository-visibility)).
2. The setup program renders `scan-config.yaml`, copies the selected runner configuration, vendors hooks, schemas and scripts, copies caller workflows, and runs verification ([quick start](../QUICK-START-5MIN.md#4-run-setup-once)).
3. **Person approves:** adopt policy and local files first, then merge the caller workflows in a second pull request because CI reads policy from the base branch ([Terraform example](../../examples/terraform-repo/README.md#two-pull-requests-config-first-callers-second)).
4. Lefthook or pre-commit calls `hooks/dispatcher.sh`; the dispatcher reads `local_hooks_enabled`, selects the operating-system implementation and runs staged-file checks at commit or exact pushed-commit checks at push ([README](../../README.md#local-hooks)).
5. Claude Code `PostToolUse` hooks scan an edited file, while the `Stop` hook performs a final scan before the agent says it is done ([fix loop](../FIX-LOOP.md#2-in-session-loop-the-friction-free-core)).
6. Thin caller workflows invoke the pinned `reusable-scan.yml` for Terraform and `code-security-scan.yml` for application code and secrets ([reusable workflows](../REUSABLE-WORKFLOWS.md)).
7. The Terraform workflow runs setup, Trivy, Checkov, TFLint and optional Snyk jobs, then aggregates results, uploads SARIF, comments on the pull request and records metrics ([workflow](../../.github/workflows/reusable-scan.yml)).
8. The application workflow detects enabled languages from trusted base policy, runs Semgrep by language and runs a Trivy secret scan ([workflow](../../.github/workflows/code-security-scan.yml)).
9. **Person decides:** review findings, approve any suppression through the registry, and make the named CI checks required in branch protection ([suppression governance](../SUPPRESSION-GOVERNANCE.md), [consumer operations](../consumer-repo-setup-guide.md#branch-protection)).
10. **Person decides and approves:** enable the optional fix loop in base-branch policy, define allowed and gated paths and a build command, configure its credentials, add the `ai-autofix` label, and provide a trusted review ([fix-loop checklist](../FIX-LOOP.md#4-enable-it-checklist)).
11. The fix loop reads trusted base configuration, lets a read-only analysis job produce a patch, scans the patch, verifies it without secrets, and lets a separate job gate, scan and push the vetted tree ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
12. **Person decides:** if a gate, cap, scan or build fails, the workflow applies the human-review label (`needs-human-review` by default, set by `fix_loop.human_review_label`) and a person resolves the pull request ([fix-loop operations](../FIX-LOOP.md#5-operating-the-loop)).

```mermaid
flowchart TD
    D[Person chooses policy and tools] --> S[Setup renders and vendors files]
    S --> H[Local Git and agent hooks]
    H --> P[Push and pull request]
    P --> C[Caller workflows]
    C --> T[Terraform and application scans]
    T --> R[SARIF, comment, metrics and status]
    R --> A{Person approves or fixes?}
    A -->|fix by hand| P
    A -->|enable, label and trusted review| F[Optional analysis job]
    F --> V[No-secret verification job]
    V --> G[Gate, rescan and push job]
    G --> P
    V -->|failure| M[Human review]
    G -->|failure| M
```

The diagram combines the four enforcement points and the split fix-loop jobs recorded by the repository ([README](../../README.md#what-it-enforces), [fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
