# Repository evidence

## Runs

- On 2026-11-30, the public `CI - Self Test` pull-request run completed successfully for dependency PR #189 ([run 46368926285](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46368926285), [PR #189](https://github.com/agenticcodingops/auto-code-scanning/pull/189)).
- On 2026-11-30, the same pull request had successful `Reusable Scan Self-Test`, `Semgrep` and `Contributor Identities` runs ([scan run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46368926313), [Semgrep run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46368926334), [identity run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46368926262)).
- The scheduled Semgrep workflow completed successfully on 2026-11-27, 28, 29 and 30 ([Nov 27 run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/45930530066), [Nov 28 run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46099109381), [Nov 29 run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46210124573), [Nov 30 run](https://github.com/agenticcodingops/auto-code-scanning/actions/runs/46337625226)).
- The CI definition has thirteen jobs: `lint`, `static-analysis`, `test-hooks`, `test-scripts`, `hidden-findings`, `orphaned-shell-suites`, `test-gitleaks-hook`, `integration`, `performance`, `scope`, `reusable-scan-self-test`, `code-security-scan-self-test` and the aggregate `ci-required` ([CI workflow](../../.github/workflows/ci.yml#L52-L738)).
- The application-code reusable workflow is exercised by its own self-test workflow, called from CI, across C# fail/pass, TypeScript fail, and Trivy secret file and folder fixtures ([app-code self-test workflow](../../.github/workflows/code-security-scan-self-test.yml), [app-code self-test tests](../../tests/python/test_app_code_self_test.py)).

## Releases, merged work and fixes

- Release 3.1.6 is dated 2026-11-23 and records the Lefthook Bash-launch fix from issue and PR #179 ([changelog](../../CHANGELOG.md#316-2026-11-23), [PR #179](https://github.com/agenticcodingops/auto-code-scanning/pull/179)).
- PR #180 merged on 2026-11-23 and changed PowerShell hooks to block when a scanner crashes or supplies no exit code ([PR #180](https://github.com/agenticcodingops/auto-code-scanning/pull/180), [changelog 3.1.5](../../CHANGELOG.md#315-2026-11-23)).
- PR #173 merged on 2026-11-22 and made missing ESLint or Prettier working directories or runners block as incomplete scans ([PR #173](https://github.com/agenticcodingops/auto-code-scanning/pull/173), [changelog 3.1.4](../../CHANGELOG.md#314-2026-11-23)).
- PR #170 merged on 2026-11-22 and established one severity mapping across scan paths ([PR #170](https://github.com/agenticcodingops/auto-code-scanning/pull/170), [severity parity tests](../../tests/python/test_severity_parity.py)).
- PR #178 merged on 2026-11-23 after a test on github.com showed that a fix-loop token with repository Contents write could push, start pull-request workflows and be refused for workflow-file changes ([PR #178](https://github.com/agenticcodingops/auto-code-scanning/pull/178), [fix-loop record](../FIX-LOOP.md#secrets)).
- Earlier recorded fixes include bounded retries for concurrent report publication in 3.0.5, exact staged-module boundaries in 3.0.4, and patch confinement plus pre-upload secret scanning in 3.0.3 ([changelog](../../CHANGELOG.md#305-2026-11-05), [changelog](../../CHANGELOG.md#304-2026-11-04), [changelog](../../CHANGELOG.md#303-2026-11-04)).

## Recorded measurements

- The performance guide sets targets of under 5 seconds per hook, under 10 seconds for all pre-commit hooks, under 60 seconds for all pre-push hooks and under 3 minutes for a full scan ([Make slow checks faster](../PERFORMANCE-OPTIMIZATION.md#performance-targets)). The hooks do not enforce time targets on consumers. A workflow in this repository applies the first three limits to scanner commands that it runs directly on test fixtures; it does not time the hooks ([Make slow checks faster](../PERFORMANCE-OPTIMIZATION.md#performance-targets)).
- Fix-loop defaults cap an analysis run at 8 turns and a pull request at 3 fix commits ([fix-loop configuration](../FIX-LOOP.md#1-configure-it-in-one-place)).
- GitHub's 1,000-result release lookup cap caused a freshness bug that was fixed in 3.1.2 ([changelog 3.1.2](../../CHANGELOG.md#312-2026-11-09)).
