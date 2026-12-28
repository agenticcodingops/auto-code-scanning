# Let an agent propose a fix

The fix loop is optional, and it is off by default. After a review of a pull request, an AI agent proposes a small fix. Separate jobs
check the fix, and then push it to the branch of the pull request.

The loop makes small fixes for reported problems. It does not refactor and does not add features. It never changes the areas that you mark as
sensitive, such as sign-in code, workflow files, hooks, secrets and `LICENSE`. It works only on a pull request that you chose, and it stops
after a fixed number of commits. If something is not clear, it asks a person.

Before you start, you need:

- the scans on GitHub, working: see [Make the check required](CI-ONLY.md);
- [the Claude Code hooks](../templates/claude/README.md), if you use Claude Code. They find problems earlier and cannot push;
- [Security model](SECURITY-MODEL.md), read by the person who is responsible for security. It says what the loop can do and what you must still protect;
- an Anthropic API key or a Claude plan. Each run uses the model, and it also uses GitHub Actions minutes. We publish no estimate of the cost. Watch your
  first runs.

## How a run goes
<a id="3-ci-loop--the-split-job-workflow"></a>

<p align="center">
  <img src="images/fix-loop-run.svg" width="520" alt="How the fix loop runs. A trusted review on a labelled pull request starts the run. The config job reads the settings from the base branch. The analyze job lets the agent write a fix; it cannot push. The verify job runs your build command and has no secrets. The apply-and-push job checks the paths and scans for secrets, then pushes, and runs no project code. If analyze, verify or apply-and-push fails, the pull request gets the label needs-human-review.">
</p>

| Job | What it may use | Runs code of the pull request | What it gives to the next job |
|---|---|---|---|
| `config` | Read access | No. It reads the base branch | The settings, and their SHA-256 |
| `analyze` | Read access. Only the step with the agent gets the key for the model | No. The agent can read and edit, but cannot build, test or run packages | The fix as a patch, and its SHA-256 |
| `verify` | Read access. No secrets and no Actions cache | Yes, through `build_verify_cmd` | Only whether it passed |
| `apply-and-push` | `AUTOFIX_TOKEN`, only in the step that pushes | No | A commit on the branch of the pull request |
| `flag-human-review` | Write access to issues and pull requests | No | The label `needs-human-review` and a comment |

The settings come from the base branch of the pull request. For a run that you start by hand, they come from the default branch. So a pull request cannot
change the rules for itself. [Security model](SECURITY-MODEL.md) describes each job.

## 1. Create the secrets
<a id="create-the-secrets"></a><a id="secrets"></a>

Create them in your repository, under Settings > Secrets and variables > Actions, or with `gh secret set NAME`, which asks for the value:

| Secret | What to create |
|---|---|
| `AUTOFIX_TOKEN` | A fine-grained personal access token for this repository only, with read and write access to Contents. GitHub adds read access to Metadata itself |
| `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` | The key for the model. One of the two is enough |

- The loop uses `AUTOFIX_TOKEN` in one step, a `git push` of the checked commit. Give it a short life, and replace it before it expires.
- Do not give it access to Workflows. Fixes to workflow files are meant to fail. We tested this on github.com on 23 November 2026: with only
  Contents, the push works and starts the workflows of the pull request, and GitHub refuses it when it changes a file under `.github/workflows/`.
- The built-in `GITHUB_TOKEN` is not enough, because its push does not start your other workflows.
- Without a key for the model, the agent makes no patch, and the run ends without a change.
- An API key is billed to your Anthropic account. An OAuth token counts against your Claude plan.

## 2. Run set-up with the fix loop

On a new branch, in the root of your repository, run set-up with your usual options and `--enable-fix-loop`. `$PLATFORM` is your
[copy of the platform](SETUP-GUIDE.md#3-get-the-release-and-the-scanners):

```bash
python "$PLATFORM/scripts/setup-scan-fix.py" --languages csharp,typescript --tier standard --enable-fix-loop
```

In PowerShell, `scripts/setup-scan-fix.ps1` does the same. Set-up:

- copies the workflow file to `.github/workflows/autonomous-fix.yml`;
- sets `fix_loop.enabled: true`, but only in a new `scan-config.yaml`. An existing file stays as it is, unless you add `--force`, which replaces the
  whole file. Change your existing file by hand in step 3;
- creates the labels `ai-autofix` and `needs-human-review`, if the GitHub CLI (`gh`) is installed and signed in;
- looks whether the secrets exist, with `gh secret list`. It never reads or stores a value. It does not see secrets of your organisation: check
  yourself that this repository can use them. If it cannot get the list, it says so.

## 3. Choose the paths and the build command
<a id="1-configure-it-in-one-place"></a>

Edit `fix_loop` in `scan-config.yaml`:

```yaml
fix_loop:
  enabled: false                 # off by default
  human_review_label: "needs-human-review"
  max_turns: 8                   # most turns of the agent in one run
  max_iterations: 3              # most fix commits on one pull request (.fix-attempts)
  allowlist_paths: ["src/", "tests/", "app/", "lib/"]   # the loop may change only these
  gated_paths: ["auth","payment","crypto","security","identity","secret","credential",
                ".github/",".claude/","hooks","lefthook.yml","scan-and-fix.ps1","scripts/",".env","LICENSE"]
  claude_code_action_ref: "anthropics/claude-code-action@d5726de019ec4498aa667642bc3a80fca83aa102"  # v1.0.148
  build_verify_cmd: "cd api && dotnet build App.slnx --nologo"   # runs in the verify job, which has no secrets
```

- `enabled` must be `true`, or the loop does nothing. The example shows the default.
- `allowlist_paths` has the only folders that the loop may change.
- `gated_paths` has words that a path must not contain, also inside an allowed folder. Read the list, and add your own sensitive areas.
- `build_verify_cmd` is the command that builds or tests the fix. If it is empty, as in the standard template, `verify` passes without
  a build.

Put the build command in a script in a folder that the loop must not change, for example
`bash scripts/ci-build-verify.sh`. Then the agent cannot change it. This does not protect against the pull request itself: its own commits can still change that script
before the loop runs. So review the script like other code.

Do not save to the Actions cache in this command. The job has no access to the cache. The usual cache actions skip the save, but another
cache client can fail, and then the fix is not pushed.

When `enabled` is `true`, the settings check requires `allowlist_paths` and a full commit SHA in `claude_code_action_ref`.

## 4. Decide who can start it

Open `.github/workflows/autonomous-fix.yml` and read its `if:`. A review or a review comment starts the loop only if all of these are true:

- the branch of the pull request is in this repository, not in a fork;
- the pull request has the label `ai-autofix`;
- the review comes from a trusted app or a trusted person.

The trusted apps are `coderabbitai[bot]`, `sonarqubecloud[bot]` and `sonarcloud[bot]`. The trusted people are those that GitHub
lists as `OWNER`, `MEMBER` or `COLLABORATOR` of the repository. Each start can push a commit and use the model on your account.

To allow fewer:

- Apps: remove the ones that you do not use from both `fromJSON('[...]')` lists. The two lists must be the same. With `[]` in both, only people can start
  the loop.
- People: remove `MEMBER` or `COLLABORATOR` from both lists.

Keep the condition `head.repo.full_name == github.repository` and the one for the label. To use another label, change it in this `if:`.

`github-actions[bot]` never starts the loop, because every workflow can write with that name. If your own review workflow must start it, let it post as a
GitHub App of its own, and add the name of that app (`<app>[bot]`) to both lists.

A person can also start the loop by hand for one pull request, from the Actions tab. That needs no label.

## 5. Pin the workflow file

In the same file, put the full commit SHA of the release in `uses:` and in `scanning_repo_ref`: see
[Choose and pin a version](VERSION-PINNING.md#pin-the-workflow-files). If you call a copy of the platform, also set `scanning_repo` to it.

Keep the four permissions of the job `fix`: `contents: read`, `actions: read`, `pull-requests: write` and `issues: write`. The called workflow cannot
have more than these. Files copied from `v2.3.6` or earlier have only `contents: read`: add the other three. See
[Workflow inputs and outputs](REUSABLE-WORKFLOWS.md#autonomous-fixyml).

## 6. Merge

Open a pull request with these changes, and merge it after a review. The loop reads its settings from the base branch, so it cannot run before the
merge.

## 7. Try it on one pull request

1. Open a small pull request, and add the label `ai-autofix`. The label alone starts nothing.
2. Let one of the trusted apps or people review it, with a comment about a real problem in an allowed folder.
3. Open the Actions tab. The jobs of the table above run one after the other.

If all of them pass, there is a new commit on the pull request, and the scans run again. If one of them fails, the pull request has the label
`needs-human-review` and a comment with the reason. In the log of `verify`, check that your build really ran.

## Look after it
<a id="5-operating-the-loop"></a>

A pull request gets `needs-human-review` when the loop reached its limit, when the fix touches a protected path, when the build failed, when a secret was found, when a file between the
jobs changed, or when the branch got new commits. Correct the problem by hand. Then set `.fix-attempts` on the branch back to `0`.

To change what the loop may touch, edit `allowlist_paths` and `gated_paths`, and merge. The loop cannot change this file itself.

The version of the agent comes with the release that you pin. To get a newer one, move `uses:` and `scanning_repo_ref` to a newer release.

Fix commits have the author `auto-code-scanning-autofix[bot] <autofix@auto-code-scanning.invalid>`. This address belongs to no account. If your
repository requires a known author, a contributor agreement or a co-author line, it may need an exception. A squash merge can add a co-author line of GitHub.

## All settings

| Setting | What it does |
|---|---|
| `enabled` | Turns the loop on |
| `max_turns` | The most turns that the agent has in one run |
| `max_iterations` | The most fix commits on one pull request |
| `build_verify_cmd` | The build command. Empty means no build |
| `human_review_label` | The label for a pull request that needs a person |
| `allowlist_paths` | The folders that the loop may change |
| `gated_paths` | Words that stop a fix if a path contains them |
| `claude_code_action_ref` | Required, but only a copy. The workflow of the release decides which version runs. Changing it here has no effect on a run |
| `required_secrets` | No longer used. Set-up knows the names itself |
| `label` | No longer used. The label is in the `if:` of the workflow file |

## Next step

[Look after the set-up](consumer-repo-setup-guide.md#regular-tasks) has the regular tasks, also for the fix loop.
