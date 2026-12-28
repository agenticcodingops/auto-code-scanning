# Maintainer guide

This page is for maintainers with write access to the repository. It covers how
releases are cut, how the release automation is set up, and how to recover when a
release goes wrong. Contributors start at [Contributing](../CONTRIBUTING.md).

## Release process

Releases are cut by [release-please](https://github.com/googleapis/release-please)
from `.github/workflows/release.yml`. **Never create a release tag or a GitHub Release
by hand.** `v2.1.0` was the last release cut by hand.

### How a release happens

1. Every push to `main` runs release-please. It reads the Conventional Commits merged
   since the last release and keeps one release PR open, titled
   `chore(main): release X.Y.Z`. That PR adds the `CHANGELOG.md` entry and sets the new
   version in `.release-please-manifest.json`, `version.txt`, and every file listed under
   `extra-files` in `release-please-config.json` (on the lines marked
   `x-release-please-version`). Those include `README.md`, adopter docs that show a pin,
   and the current release tag used as `reusable-scan.yml`'s `scanning-repo-ref` default.
   On a marked line, release-please replaces only the first `X.Y.Z`, so a marked line holds
   one version: the current one. When you add a pin to a doc, mark its line and list the
   doc under `extra-files`. `tests/python/test_release_config.py` checks that every listed
   file has at least one marked line, and that each marked line holds the current version.
2. CI runs on the release PR like on any other. Review it, and squash-merge it when you
   want to release.
3. The run on that merge creates the tag `vX.Y.Z` on the merge commit and a GitHub
   Release with the same notes.
4. Publishing the release starts the **Release Verification** workflow
   (`release-verify.yml`) on the tag. Its logs and job summaries record what the release
   installs: the exact Checkov, Trivy and TFLint versions, the TFLint ruleset versions and
   the digest of the Trivy checks bundle. It fails if a scanner wrote no report.
5. Consumers move their pins: see [VERSION-PINNING.md](VERSION-PINNING.md).

To regenerate the release PR without a new commit, for example after a change to
`release-please-config.json`, run **Actions → Release → Run workflow** on `main`.

The configuration is `release-please-config.json` (release type `simple`, tags
`vX.Y.Z`) and the last released version is in `.release-please-manifest.json`. The
`simple` release type also keeps the version in `version.txt`, so a checkout of any
release can tell its version. No floating major tag (such as `v3`) is published.

The commit types that decide the version are listed in
[Contributing](../CONTRIBUTING.md#commit-types-decide-the-version). release-please splits
a commit message at every blank line that is followed by a Conventional Commit header,
and reads each part as its own entry. Keep such lines out of commit bodies and PR
titles unless you mean them as entries.

### Forcing a version

The next release PR proposes exactly the version named by a `Release-As:` footer in a
commit that lands on `main`. A squash merge keeps only the PR title, so put the footer in
the PR description, as a commit override that repeats the title:

```text
BEGIN_COMMIT_OVERRIDE
feat(scan): <the PR title>

Release-As: 3.0.0
END_COMMIT_OVERRIDE
```

A footer typed into the squash commit message when merging works too.

### Merging pull requests

**Squash-merge every PR, release PRs included**, with the repository's default squash
commit message set to the pull request title:

- The PR title is the commit release-please reads. It must be a Conventional Commit; it
  decides the bump and becomes the changelog entry.
- When a PR carries several changes that each deserve an entry, list them in the PR
  description between `BEGIN_COMMIT_OVERRIDE` and `END_COMMIT_OVERRIDE`, one
  Conventional Commit per paragraph. release-please reads those instead of the title.
- A merge commit would put every commit on the branch into the changelog, and the PR
  title a second time: GitHub writes the title into the merge commit's body, where
  release-please reads it as one more entry. Its `Merge pull request …` subject can
  also make `bypass-detection.yml` warn.
- A squash-merged release PR leaves `chore(main): release X.Y.Z (#N)` as the head of
  `main`, and the release tag points to that commit.

### The `CI required` check

`CI required` is the last job of `ci.yml` and the aggregate of all its other jobs, so one
required status check covers them all, `Static analysis`, `Integration shell suites` and both
reusable-workflow self-tests included. It fails on a failed, cancelled, missing or
unexpected job. A skipped job fails it too, unless it is a self-test that `CI scope`
reported as not applicable because the pull request changes documentation only. The job
summary lists every result.

`Contributor identities` runs in its own workflow, so `CI required` does not cover it. It
must stay a required check of its own.

The self-tests run inside `ci.yml` rather than behind `paths:` filters, because a required
check whose workflow is filtered out never reports and leaves the pull request pending.
`release-verify.yml` still runs the scan self-test separately on each release tag.

### The Claude review

`claude-code-review.yml` (job `claude-review`) reviews each head commit of a pull request once and posts one
summary comment. The comment starts with these two lines, each SHA in full, 40 characters:

```text
Reviewed head: <SHA of the pull request's head>
Merge base: <SHA of its merge base with the base branch>
```

Merge tooling can read the first line to tell which commit was reviewed. The model does not choose these values: the
workflow reads the live head, checks out that commit, and gives both SHAs to the guard, a hook that sees
every tool call of the review. The guard refuses the comment command while the summary does not start
with exactly these lines. It also refuses an inline comment whose `commit_id` is not that head: the action would
otherwise put the comment on the newest commit. A push during a review does not change which commit is checked out and
named; its own run reviews the new head.

**The record.** The summary is posted before the job has checked the run. After a full review, the last step writes down
which summaries it has checked, in a comment of its own by the job token (`github-actions[bot]`, type Bot). There is one
such comment per pull request, and later runs update it:

```text
Note from the review job, not a review: the job has checked the run behind the summary comment named below, so a re-run does not review this commit again.

Commit: <SHA of the reviewed head>
Summary comments: <comment ids, with a space between them>
```

The job does not edit a summary to show that it passed the check. GitHub would show `github-actions[bot]` as its editor,
and a merge check that refuses a review edited by another account would refuse every good review (#230). Do not edit one
by hand either. The job replaces the text of a summary that passed the check only when that summary no longer counts:

- **No record covers it:** the pull request went back to an earlier commit and the record names the newer one, or the
  record could not be written or was deleted.
- **It is for another diff:** the pull request now has another merge base.
- **Another summary of the same head does not count:** the job then replaces all of them before it reviews the head
  again, so an old summary never stands in for the new review.

A later run skips the head only when every summary by `claude[bot]` that names it also names the current merge base and
is in the record. The record counts only if its author is right, its whole text matches and it names this head. Otherwise
the text of every summary of this head is replaced by one that says it is not a pass, and the head is reviewed again. A
summary that does not count comes, for example, from a run that was stopped by force before the check, from a time when the pull request had another base
branch, or from before the record was added. If a pull request goes back to an earlier commit, the record names the newer
one, so the earlier commit is reviewed again too.

Limits of the record:

- A merge check may count a summary by its first line alone. An issues line only decides whether the review is clean. So
  between the summary and the last step a summary can count that no job has checked. The last step also runs after a
  cancel and then replaces the summary of a review that did not finish. Only a run that is stopped by force or loses its
  runner, or one that cannot replace the text, can leave one behind. The merge check should also ask for a green
  `claude-review` job on that head. To clear such a summary, re-run the job. If the job named the comment in *Delete this
  comment*, delete it by hand first.
- Every workflow of the repository that can write to pull requests posts as `github-actions[bot]`. Someone who can change
  a workflow on a branch can post an exact copy of the record. That can make the job skip a head that has a summary by
  `claude[bot]`, and a skipped job is green, so a merge check that asks for a green job does not notice it. It cannot
  create a review. Protect this with review of workflow changes and with who may push.

The review starts at least four review agents, one each for correctness, security, regressions and test coverage.
After the run, the step *Check that a full review was posted* counts the agents in the run's own result
file.

**Inline comments** are posted during the review (`classify_inline_comments: "false"`). By default the action would hold them
and post them after the review, where one that GitHub refuses is only logged. Now the model sees the refusal. It is told to post
the comment once more and, if that fails too, to write the finding in the summary. Nothing checks that it does.

**What the check does not prove.** The job counts the agents that were started and that finished. It does not prove which
topic each one covered: four agents that all looked at correctness would pass. It also does not prove that an agent read
the saved diff of the named commit. The prompt asks for that, but `gh pr diff`, which shows the live head, stays allowed,
so after a push during the review an agent can have read newer code.

The job fails with the error *No full review* in these cases:

- **The agents did not do their work:** fewer than four were started, or one that was started did not finish. The
  guard already refuses a summary before four agents have started.
- **The review action did not end well:** its conclusion is not `success`, or its step failed. The review may be incomplete.
  With no conclusion at all, the action did not run, or it ended with an error: read the log of the step *Run Claude Code
  Review*. If the workflow validation failed, update the branch from the default branch, because a re-run uses the old
  file again.
- **The summary is missing:** the review ended well, but no comment by the review app names this head and its merge base.

The step then replaces the text of every summary of this head with the reason, so none of them counts as a review, and
writes no record. Re-run the job to try again. These errors need more than that, or mean something else:

- *Delete this comment*: a summary that must not count any more could not be replaced. Delete the comment that the error
  names by hand, then re-run the job.
- *Review not recorded*: the review in the named comment was complete, but the record could not be written. Re-run the
  job, which reviews the head again.
- *Review not checked*: the comments of the pull request could not be read. Re-run the job.

A green check is not always a review. These runs stay green, say why in an annotation, and post nothing:

- *Review skipped*: the pull request is a draft or closed, or this head already has its checked review. Marking a draft
  ready starts a review.
- *Not reviewed*: the pull request changes `claude-code-review.yml` itself. The action does not run then, so use
  another reviewer. If a summary of this head is there all the same, the job replaces it and fails.

A review that someone requests by mentioning Claude in a comment comes from `claude.yml`, not from this workflow. It has none
of the lines above and no job checks it, so merge tooling that looks for them does not count it.

The job is skipped as a whole for a pull request that a bot opened, and for a push by a bot. The step that saves the diff
fails when GitHub cannot serve it, for example because it is too large. `tests/python/test_review_comment_guard.py` tests
the guard and these steps.

### The release GitHub App

`release.yml` writes with an installation token of the organization's release GitHub
App, not with `GITHUB_TOKEN`. GitHub starts no workflow for a PR, tag or release created
with `GITHUB_TOKEN`, but it does for one created with an App's token: CI runs on the
release PR, and publishing the release starts its verification run. The workflow's
`permissions:` block governs only `GITHUB_TOKEN`.

- **Owner:** the App belongs to the `agenticcodingops` organization, not to a person.
  Organization owners and the App's managers administer the App's settings and private
  keys. Only organization owners can change its installation, including which
  repositories it covers: the App manager role cannot install or uninstall an App.
  Release PRs, release commits, tags and releases show the App's bot account as their
  author.
- **Where its credentials live:** the App's client ID is the organization variable
  `RELEASE_APP_CLIENT_ID`, and its private key the organization secret
  `RELEASE_APP_PRIVATE_KEY` (Organization settings → Secrets and variables → Actions).
  Both are shared with selected repositories, and this repository must be one of them.
  The App's installation (Organization settings → GitHub Apps → the App → Configure)
  must include this repository too.
- **What each run gets:** the *Mint the release token* step runs
  `actions/create-github-app-token` with that client ID and key. It sets no `owner` or
  `repositories`, so the token covers this repository only, and it asks for these
  permissions and nothing else:
  - Contents: write (release branch, commits, tags, releases)
  - Workflows: write (the release-managed default tag in `reusable-scan.yml`)
  - Pull requests: write (the release PR)
  - Issues: write (the labels and comments release-please puts on the release PR)

  Metadata read comes with every token. The App's installation must grant at least these
  permissions, or minting fails. The token expires within an hour and is revoked when the
  job ends. Workflows permission lets release-please update the marked default in
  `reusable-scan.yml`; without it, GitHub rejects the release PR's workflow-file change.
- **Rotating the private key:** an App's private key has no expiry date, so rotate it on
  the organization's schedule, and at once if it may have leaked or when someone who held
  a copy leaves.
  1. In the App's settings (Organization settings → Developer settings → GitHub Apps →
     the App), generate a new private key.
  2. Replace the value of the `RELEASE_APP_PRIVATE_KEY` organization secret with the new
     key.
  3. Run **Actions → Release → Run workflow** on `main` and check that *Mint the release
     token* passes.
  4. Delete the old key in the App's settings, and any downloaded copy of either key.
- **When it fails:** if the variable or the secret is not shared with this repository,
  the Release workflow stops at *Require the release App's client ID and private key*. If
  the key was deleted or is wrong, the App is not installed on this repository, or the
  installation lacks one of the permissions, it fails at *Mint the release token*.
  Nothing is released until it is fixed.

### Recovering from a bad release

Never move, delete or re-create a published tag: consumers pin the commit it points to.

- **The release PR proposes the wrong version:** land a `Release-As:` footer on `main`,
  as in [Forcing a version](#forcing-a-version).
- **The release PR's notes are wrong:** edit the description of the merged PR that
  produced the entry, add a `BEGIN_COMMIT_OVERRIDE` … `END_COMMIT_OVERRIDE` block with the
  corrected message, then run **Actions → Release → Run workflow** on `main`. Do not edit
  the release PR itself: release-please rewrites it on every run.
- **A released version is broken:** fix forward. Merge a `fix:` or `revert:` commit,
  release the next patch, and edit the broken release's notes on GitHub to name the
  version that replaces it.
- **Release Verification failed on a tag:** read the failing job. A scanner that wrote
  no report means the release is broken: fix forward as above. If the run died before
  any scan ran (checkout, runner loss), re-run its failed jobs.
- **The release PR was merged but no release was created** (the Release run failed or
  was skipped): run **Actions → Release → Run workflow** on `main`. release-please finds
  the merged PR, still labelled `autorelease: pending`, and creates the tag and the
  release. Until then it opens no new release PR.
- **Back to manual releases (rollback):** first save the `extra-files` list from
  `release-please-config.json`; the manual steps below need it. Then delete `release.yml`, `release-verify.yml`,
  `release-please-config.json`, `.release-please-manifest.json` and
  `tests/python/test_release_config.py` (it reads those files). Keep the `workflow_call`
  trigger in `reusable-scan-self-test.yml`: `ci.yml` calls it too. In `.github/pin-freshness.json`,
  remove the `release-schema` entry and the `.github/workflows/release.yml` location, or
  `tests/python/test_pin_freshness.py` fails on the missing files. Then cut releases by hand
  again, as up to `v2.1.0`: add the `CHANGELOG.md` entry, set the new version in
  `version.txt` and on the `x-release-please-version` lines of every file in the saved `extra-files` list, create an annotated tag on the release commit with
  `git tag -a vX.Y.Z -m "<summary>"`, and push it. Tags and releases created in the
  meantime stay valid.

## How consumers pick up a release

The platform does not update installed consumers automatically. A consumer resolves
the new release tag's full commit SHA, re-vendors complete `hooks/` (including its
library), shared `scripts/` and `schemas/` byte for byte from that revision, then
updates workflow `uses:`, pre-commit `rev:`, IaC `scanning-repo-ref` and optional
fix-workflow `scanning_repo_ref` to that same SHA. Setup refreshes caller templates,
so it runs **before** the consumer restores SHA pins and project-specific settings.
For pre-commit, save the existing runner configuration outside the repository and begin
setup and verification with the new tier template and its tag-based revision. Setup
keeps an existing runner file, and verification requires exact template settings.
After template verification, restore reviewed customizations and set the full SHA;
validate and test the final configuration separately. Review policy and schema
migration, make a scanned commit, then check hosted checks on an adoption pull
request. See [Upgrade to a newer release](UPGRADING.md) and
[Migrate an existing scan](CONSUMER-MIGRATION.md).

Keep this in mind when a change alters vendored files, schemas or workflow inputs:
record the consumer action as a Conventional Commit entry in the `BEGIN_COMMIT_OVERRIDE`
block (see above). Release-please does not read other PR description text, so plain
prose there does not reach the release notes.

## Pin inventory

Every version pin in the repository, and how pin updates arrive, is listed in
[the pin inventory](maintainers/PIN-INVENTORY.md) and
[pin freshness](PIN-FRESHNESS.md). The steps to move a scanner to a new version are in
[scanner maintenance](maintainers/SCANNER-MAINTENANCE.md).

## Severity code

[maintainers/SEVERITY-IMPLEMENTATION.md](maintainers/SEVERITY-IMPLEMENTATION.md) lists the
scripts that turn a scanner's severity into one of four levels, and the differences between
them that are kept on purpose.

## Mutation tests

A weekly workflow checks that the tests notice changes to the two gate scripts. How to run it,
the recorded scores and the survivors it accepts: [Mutation testing](maintainers/MUTATION-TESTING.md).

## Codex tasks

Maintainers can hand a coding task to OpenAI Codex on a GitHub-hosted runner with the `Codex task`
workflow; it returns a patch to apply by hand. Setup and use: [Codex tasks](maintainers/CODEX-TASKS.md).
