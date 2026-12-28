# Limits

- A clean local scan does not replace hosted CI, which is the authoritative check ([README](../../README.md#when-the-checks-run)).
- The repository publishes no estimate for CI minutes, local first-run duration or fix-loop cost; users must measure their own runs ([Tools to install first](../PREREQUISITES.md#cost-and-run-time)).
- First runs can require network access for Trivy checks and TFLint rules, and local tools already on `PATH` are not all locked by this repository ([pin inventory](../maintainers/PIN-INVENTORY.md#dependabot-configured-here)).
- The setup guide gives supported version floors but does not claim that every combination has been tested ([Complete set-up](../SETUP-GUIDE.md#tool-versions)).
- Windows scanner installation supports x64 only, not Windows ARM64 ([Tools to install first](../PREREQUISITES.md#windows)).
- macOS system Bash 3.2 is too old; the hooks require Bash 4.4 or later ([Tools to install first](../PREREQUISITES.md#macos)).
- Local performance targets are not enforced by timeouts, so a slow hook is not stopped ([Tools to install first](../PREREQUISITES.md#cost-and-run-time)).
- A language enabled in the same pull request as its code is not scanned by the application CI workflow until that configuration reaches the base branch, when languages are detected automatically ([application example](../../examples/app-repo/README.md#add-the-files-in-two-pull-requests)).
- The optional fix loop is for small, targeted fixes, not refactors or feature work, and it refuses gated security-sensitive paths ([fix loop](../FIX-LOOP.md)).
- The fix-loop verifier runs pull-request code without secrets; its path gate controls agent changes but does not make pre-existing pull-request code trusted ([fix-loop trust boundary](../SECURITY-MODEL.md#the-build-command-runs-code)).
- An empty `build_verify_cmd` means a successful verification job does not prove that a build ran ([fix loop](../FIX-LOOP.md#3-choose-the-paths-and-the-build-command)).
- The local Semgrep hooks ignore `.semgrepignore`. From version 3.2.0, staged files can be excluded with `languages.<name>.semgrep_hook_exclude` in `scan-config.yaml`, which hosted scans do not read; with v3.1.7 or older the setting has no effect ([Local checks, one by one](../HOOK-REFERENCE.md#excluding-staged-files-from-semgrep)).
- From version 3.2.0, a file that Semgrep cannot fully parse or match gives a warning in the local hooks, not a block, so it may be only partly scanned, or not at all, in a run that passes. In versions 3.0.0 to 3.1.7, these errors block the commit. From 3.2.0, passing `--strict` to the hook blocks them, but then it reports only a tool error, and `SCAN_ALLOW_TOOL_ERRORS=1` turns the block off ([Local checks, one by one](../HOOK-REFERENCE.md#semgrep-warnings)).
- Open issue #38 tracks keeping actions, tools, providers and images current, while issue #131 tracks the weekly pin-freshness work ([issue #38](https://github.com/agenticcodingops/auto-code-scanning/issues/38), [issue #131](https://github.com/agenticcodingops/auto-code-scanning/issues/131)).
- Open issue #187 asks to align the review workflow with its reference configuration and add a mutation runner ([issue #187](https://github.com/agenticcodingops/auto-code-scanning/issues/187)).

License: Apache License 2.0 ([LICENSE](../../LICENSE), [README](../../README.md#contributing-security-and-licence)).
