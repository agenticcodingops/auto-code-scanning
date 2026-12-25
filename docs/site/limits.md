# Limits

- A clean local scan does not replace hosted CI, which is the authoritative check ([README](../../README.md#what-it-enforces)).
- The repository publishes no estimate for CI minutes, local first-run duration or fix-loop cost; users must measure their own runs ([prerequisites](../PREREQUISITES.md#cost-and-run-time)).
- First runs can require network access for Trivy checks and TFLint rules, and local tools already on `PATH` are not all locked by this repository ([pin inventory](../maintainers/PIN-INVENTORY.md#dependabot-configured-here)).
- The setup guide gives supported version floors but does not claim that every combination has been tested ([setup guide](../SETUP-GUIDE.md#1-prerequisites)).
- Windows scanner installation supports x64 only, not Windows ARM64 ([prerequisites](../PREREQUISITES.md#windows)).
- macOS system Bash 3.2 is too old; the hooks require Bash 4.4 or later ([prerequisites](../PREREQUISITES.md#macos)).
- Local performance targets are not enforced by timeouts, so a slow hook is not stopped ([prerequisites](../PREREQUISITES.md#cost-and-run-time)).
- A language enabled in the same pull request as its code is not scanned by the application CI workflow until that configuration reaches the base branch, when languages are detected automatically ([application example](../../examples/app-repo/README.md#two-pull-requests-config-first-callers-second)).
- The optional fix loop is for small, targeted fixes, not refactors or feature work, and it refuses gated security-sensitive paths ([fix-loop limits](../FIX-LOOP.md#6-limits--non-goals)).
- The fix-loop verifier runs pull-request code without secrets; its path gate controls agent changes but does not make pre-existing pull-request code trusted ([fix-loop trust boundary](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
- An empty `build_verify_cmd` means a successful verification job does not prove that a build ran ([fix loop](../FIX-LOOP.md#3-ci-loop--the-split-job-workflow)).
- Open issue #188 says explicit Semgrep hook targets ignore `.semgrepignore`, so consumers cannot yet use that file to exclude staged targets ([issue #188](https://github.com/agenticcodingops/auto-code-scanning/issues/188)).
- Open issue #38 tracks keeping actions, tools, providers and images current, while issue #131 tracks the weekly pin-freshness work ([issue #38](https://github.com/agenticcodingops/auto-code-scanning/issues/38), [issue #131](https://github.com/agenticcodingops/auto-code-scanning/issues/131)).
- Open issue #187 asks to align the review workflow with its reference configuration and add a mutation runner ([issue #187](https://github.com/agenticcodingops/auto-code-scanning/issues/187)).

License: Apache License 2.0 ([LICENSE](../../LICENSE), [README](../../README.md#contributing-security-and-license)).
