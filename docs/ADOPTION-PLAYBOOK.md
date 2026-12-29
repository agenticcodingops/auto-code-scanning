# Roll out to a team

This plan brings the checks to many repositories and people without stopping their work. You start with the pull request check
everywhere, then add local checks with a few developers, and make them stricter only when they work well.

Before you start, you need:

- one repository where [the pull request check](CI-ONLY.md) already works;
- somebody who answers questions, and who can approve exceptions: see [Approve an exception](SUPPRESSION-GOVERNANCE.md).

Move to the next step when a team meets the conditions. The numbers and weeks on this page are suggestions for a start, not industry
figures. Set your own after the first weeks.

## 1. Add the pull request check to every repository

Follow [Make the check required](CI-ONLY.md) in each repository. Nobody has to install anything. Record or correct the old findings before you
make the check required, so that it does not block everybody on the first day.

## 2. Choose champions

A champion is a developer who uses the checks every day, helps the team and tells you what does not work. Choose people who work in
the scanned languages, are at home on the command line, are trusted by the others, and have an hour or two a week for it.

In the first two weeks, a champion installs the checks in their own repository, does the whole way from commit to pull request, and
writes down what was hard. After that, a champion:

- helps others with the installation;
- looks at false positives, and asks for a reviewed exception when it is right;
- meets the other champions, for example once a month;
- proposes better hooks and better pages.

## 3. Start with the starter tier

Goal: a few developers use the local checks and trust the results.

1. Install the local checks with the starter tier in the repositories of the champions: see
   [Scan on your own computer](QUICK-START-5MIN.md).
2. Use them for at least two weeks before you measure.
3. Ask for feedback about speed, false positives and messages that are not clear.

With pre-commit, the starter tier has the Trivy secret check, a check for private keys, and format checks. Lefthook has all its hooks in every
tier. So tell people which runner they have: "starter" alone does not say which hooks run.

Move on when, over at least three good weeks:

- more than 95% of the commits pass the hooks;
- nobody complains about speed, and all commit hooks together need less than 10 seconds;
- the feedback is neutral or good.

## 4. Move to the standard tier

Goal: check Terraform as well as secrets on each computer.

With Lefthook, this move changes no hook: every tier has the same ones, Terraform included. Do only steps 1, 3 and 4, and check that
Terraform, Trivy, TFLint and Checkov work on every computer. The page in step 2 is for pre-commit.

1. Record the old findings in a reviewed baseline: see [Exceptions and old findings](SETUP-GUIDE.md#exceptions-and-old-findings).
2. Move the repositories of the champions first: see [Move to a stricter tier](TIER-UPGRADE-GUIDE.md). Turn on a new scanner only when its tool and its
   settings are on every computer.
3. Then move about half of the repositories of the team.
4. [Measure](#measure).

Move on when, after at least four weeks:

- fewer than 10% of the commits skip the hooks;
- more than 80% of the commits pass the hooks;
- fewer pull requests fail the scan than before;
- the way to approve exceptions works.

## 5. Move to the strict tier

Goal: the same limits on each computer as on the pull request, and more.

With pre-commit, strict adds these hooks. With Lefthook, nothing changes.

| Hook | When | What it does |
|------|-------|-------------|
| `checkov-strict` | Push | Blocks CRITICAL and HIGH. [No severity counts as HIGH](HOOK-REFERENCE.md#checkov-strict) |
| `trivy-iac-full` | Push | Blocks Terraform findings of every severity |
| `validate-suppressions` | Commit | Checks the exceptions file |
| `terraform_docs` | Commit | Writes the Terraform documentation. It needs `terraform-docs` |
| `check-added-large-files`, `check-merge-conflict` | Commit | Refuse files over 500 KB, and marks that are left from a merge conflict |

The strict template of `scan-config.yaml` also sets `fix_loop.enabled: true`. A repository that moves up from standard keeps its own
`scan-config.yaml`, so its value stays as it was, normally `false`. After a new installation with the strict tier, set it to `false` if
you want only the scans.

1. Start with the repositories of the champions, and then move most of the others.
2. Review all exceptions every three months. The Terraform scan on GitHub already refuses an exceptions file with an entry that is not valid or has expired.
3. Ask the developers for feedback again.

You are there when fewer than 5% of the commits skip the hooks, fewer pull requests fail for a security reason than before
you had local checks, every exception has a valid reason, and the feedback is neutral or good.

## Measure
<a id="collecting-metrics"></a>

| Number | Starter | Standard | Strict |
|--------|---------------|----------------|---------------|
| Commits that pass the hooks | Over 95% | Over 80% | Over 80% |
| Commits that skip the hooks | Not used | Under 10% | Under 5% |
| Time for all commit hooks | Under 10 s | Under 10 s | Under 10 s |
| Time for all push hooks | Not used | Under 60 s | Under 60 s |

`scripts/collect-scan-metrics.ps1` (PowerShell 7) gives rough numbers for one repository. Set-up does not copy it. Run it from your copy
of the platform (`$Platform`, from [Complete set-up](SETUP-GUIDE.md#3-get-the-release-and-the-scanners)), in the root of your repository:

```powershell
# Last 30 days (default), written to .scan-results/metrics/
& "$Platform/scripts/collect-scan-metrics.ps1"

# Last 90 days, with more detail
& "$Platform/scripts/collect-scan-metrics.ps1" -Days 90 -Detailed

# Another output directory
& "$Platform/scripts/collect-scan-metrics.ps1" -OutputPath ./metrics
```

It writes `metrics-YYYY-MM-DD.json` and `metrics-latest.json`, and compares them with the last ones in the same folder. In
GitHub Actions, `-UploadArtifact` gives the path and a name to a later upload step.

Know what the numbers mean:

- Commits that skip the hooks: this is only a guess. The script counts the commits whose first line is not a Conventional Commit. It cannot see
  `--no-verify`.
- Commits that pass: the script does not count commits. It counts the runs of single hooks and the failures in the log of pre-commit in your user
  profile, which is not only for this repository. Without that log, it calculates the number from the guess above. It does not count Lefthook. It works
  only on Windows: on macOS and Linux, the script prints `Failed to collect hook metrics` and shows 0, which does not mean that every hook failed. So do not
  compare this number with the targets in the table. For those, let the champions write down for a week how many commits they tried, and how many of
  them the hooks stopped.
- Findings: they come from `.scan-results/unified-results-latest.json`, which `scripts/aggregate-scan-results.ps1` writes. Without that file, the number is
  zero. This script is also only in your copy of the platform.

To find a slow hook, see [Make slow checks faster](PERFORMANCE-OPTIMIZATION.md).

## Questions people ask

| What people say | What you can answer |
|-----------|----------|
| "The hooks are too slow." | The target is 10 seconds for a commit. [Measure the hooks](PERFORMANCE-OPTIMIZATION.md), and move a slow one to push |
| "There are too many false positives." | [Handle a false positive](FALSE-POSITIVES.md) has the steps. The local hooks and the pull request check read different files |
| "A tool is missing." | Install it and try again. Set-up does not install scanners. See [Fix a scanning problem](TROUBLESHOOTING.md#commit-blocked-tool-not-found) |
| "I must commit now." | Correct the finding or the missing tool. In an emergency, `git commit --no-verify` skips the local hooks only. The pull request is still scanned. Write down why you needed it |
| "Exceptions are too much paperwork." | An exception records a risk that somebody accepted, and for how long. [Who must approve it](SUPPRESSION-GOVERNANCE.md#who-approves-and-for-how-long) depends on the severity |

## Go back a step

If a stricter tier stops people from working:

1. Restore the old file of your runner, and the copied files of the release that belong to it.
2. Install the hooks again, with the push hook if you use pre-commit, and check them.
3. Find the reason: false positives, speed, or old findings without a baseline.
4. Correct it before you try again.

## Add the fix loop later

The fix loop is optional and separate. An agent proposes a small fix on a pull request, and it can push code. Do not turn it on for a team until:

- the team uses the standard or strict tier, and most commits pass;
- the person responsible for security has approved both lists in `scan-config.yaml`: `allowlist_paths`, the folders that the loop may
  change, and `gated_paths`, the sensitive paths that it must never change, such as `auth`, `payment`, `crypto`, `.github/`, `.claude/`
  and `scripts/`. If the check of these paths cannot decide, it refuses the fix
  ([Which files the loop may change](SECURITY-MODEL.md#which-files-the-loop-may-change));
- the secrets exist as tokens for one repository only;
- somebody looks after pull requests with the label `needs-human-review`;
- the team has read [Security model](SECURITY-MODEL.md).

Then follow [Let an agent propose a fix](FIX-LOOP.md) in one repository. Set-up already installs the
[Claude Code hooks](../templates/claude/README.md), which scan edits on a developer's computer. They need no pull request and no token that can push, but they run with the
permissions of the developer.

## Next step

[Look after the set-up](consumer-repo-setup-guide.md) has the regular tasks for each repository.
