# Use only the pull request check

This guide continues after the README's first step, [add one file](../README.md#start-here-add-one-file).
It takes you from the first result to a check that must pass before a merge. You install
nothing on your computer, and you do not need the setup program, `scan-config.yaml` or the local
hooks.

**Before you start:** the workflow file is in an open pull request, and GitHub Actions is allowed
to run in your repository. For the commands, use Bash and the
[GitHub CLI](https://cli.github.com/) (`gh`), signed in. The website shows the same information.

| Step | Result |
|---|---|
| [1. Read the result](#1-read-the-result) | You know what was found |
| [2. Deal with each finding](#2-deal-with-each-finding) | The check passes |
| [3. Pin the exact commit](#3-pin-the-exact-commit) | The scan cannot change without a pull request |
| [4. Merge, then require the check](#4-merge-then-require-the-check) | A failed check stops a merge |

## 1. Read the result

Open the **Checks** tab of the pull request. A scan has several jobs, and each one can fail.

| Scan | Where the findings are | What fails the check |
|---|---|---|
| **Terraform** | A pull request comment headed **Security Scan Results**, with up to 20 findings | A CRITICAL or HIGH finding |
| **C#, TypeScript or JavaScript** | The log of the failed job, in its `Gate on findings` or `Gate on secret findings` step. There is no comment | A Semgrep rule marked `ERROR`, or a CRITICAL or HIGH secret |

Both scans also send their results to GitHub code scanning (the repository's **Security** tab), if
the repository has it. TFLint results are not sent there.

To see the log of a failed job in your terminal:

```bash
gh run list --event pull_request --commit "$(git rev-parse HEAD)" \
  --json databaseId,workflowName,conclusion
gh run view <run-id> --log-failed
```

For the full list of Terraform findings, use the commands in
[handle a false positive](FALSE-POSITIVES.md#1-get-the-findings-fingerprint).

**Failed with no finding?** The scan could not finish, and an unfinished scan never passes. The
log names the cause. Common ones:

- **Uploading results fails in a private repository.** The repository has no code scanning. Add
  `upload-sarif: false` under `with:`.
- **`Resource not accessible by integration`.** A permission is missing. Copy the whole
  `permissions:` block from the README's file.
- **The setup job fails in the Terraform scan.** `cloud-provider` must be `aws`, `azure` or `gcp`.

[Troubleshooting](TROUBLESHOOTING.md#ci-sarif-upload-fails) has more.

## 2. Deal with each finding

The scan reads the whole repository, so the first run also shows old problems.

- **It is real.** Fix it in this pull request or in one before it. Replace a leaked secret at the
  service that issued it: deleting the line is not enough.
- **It is wrong, or you accept the risk.** Follow [handle a false positive](FALSE-POSITIVES.md).
- **There are too many to fix now.** Add `fail-on-findings: false` under `with:`, and plan when
  you will remove it. The scan still runs, but findings no longer fail the check. In the C# and
  TypeScript scan, this also removes the findings from the job log, so use it there only if you
  can read them in GitHub code scanning.

Push the change. The scan runs again. **Expected result:** every job is green. The Terraform
comment ends with `Scan gate passed.`

## 3. Pin the exact commit

A release tag names a version, but a tag can be moved. A commit SHA, the 40-character number of
one commit, cannot. Print both for the newest release:

```bash
TAG="$(gh release view -R agenticcodingops/auto-code-scanning --json tagName -q .tagName)"
gh api "repos/agenticcodingops/auto-code-scanning/commits/$TAG" -q '.sha + " # " + "'"$TAG"'"'
```

In each workflow file, replace the part after `@` with that line. In the Terraform file, also add
`scanning-repo-ref` with the same SHA. The C# and TypeScript file has no such setting:

```yaml
jobs:
  terraform-scan:
    uses: agenticcodingops/auto-code-scanning/.github/workflows/reusable-scan.yml@<commit-sha> # <tag>
    with:
      cloud-provider: aws
      scanning-repo-ref: <commit-sha>
```

Push, and check that the scan is green again. [Version pinning](VERSION-PINNING.md) gives the
reasons.

## 4. Merge, then require the check

Merge the pull request. From now on, the scan runs on every pull request and on every push to
`main`. If your default branch has another name, change `branches:` in the file.

A failed check does not stop a merge by itself. An administrator of the repository must make the
checks required:
[branch protection](consumer-repo-setup-guide.md#branch-protection) lists the job names. Require
every job of the scan, not only the last one.

**Check that it works:** on a test branch, add a finding on purpose, open a pull request and see
that GitHub blocks the merge. For Terraform, this rule opens SSH to the whole internet:

```hcl
resource "aws_security_group_rule" "scan_test" {
  type              = "ingress"
  from_port         = 22
  to_port           = 22
  protocol          = "tcp"
  cidr_blocks       = ["0.0.0.0/0"]
  security_group_id = "sg-123"
}
```

For TypeScript or JavaScript, this file runs code that comes from a web request:

```js
function run(req, res) {
  eval(req.query.code);
}
module.exports = run;
```

For C#, use a finding from your first scan, if it had one. Afterwards, close the pull request
without merging it, and delete the branch.

## Move to a newer release

Read the [changelog](../CHANGELOG.md) from your version to the new one. Then repeat
[step 3](#3-pin-the-exact-commit) in a pull request. A newer release can report findings that the
old one did not. To go back, revert that pull request.

## Remove it

1. Remove the scan's jobs from the required checks. Otherwise every pull request waits for a
   check that never comes.
2. Delete the workflow files in a pull request. Also delete `.scan-suppressions.yaml`,
   `.scan-baseline/`, `.semgrepignore` and `trivy-secret.yaml` if you created them only for this
   scan.

Earlier comments and code scanning results stay in GitHub.

## Next step

- Find problems before you push: [quick start](QUICK-START-5MIN.md) for the local hooks.
- Change what the scans check: [reusable workflows](REUSABLE-WORKFLOWS.md).
- Roll it out to more repositories: [adoption playbook](ADOPTION-PLAYBOOK.md).
