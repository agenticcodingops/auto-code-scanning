#!/usr/bin/env python3
"""Decide whether the reusable-workflow self-tests apply to this CI run.

Deny by default. "not-applicable" needs a pull request in which every changed path is
on the allowlist below: paths that no reusable workflow and no self-test reads. Any
other path, an empty diff, a git error or any event other than pull_request means
"applies". `CI required` accepts a skipped self-test only on "not-applicable".

Changed paths come from the pull request, so they are counted here and never printed.
"""
import os
import re
import subprocess
import sys

APPLIES = "applies"
NOT_APPLICABLE = "not-applicable"

ALLOWED_PREFIXES = ("docs/", "archive/", ".github/ISSUE_TEMPLATE/")
ALLOWED_FILES = {"LICENSE", ".github/pull_request_template.md"}


def is_docs_only(path):
    """True for an allowlisted path. A top-level Markdown file has no slash."""
    return (path in ALLOWED_FILES
            or path.startswith(ALLOWED_PREFIXES)
            or ("/" not in path and path.endswith(".md")))


def classify(paths):
    """Return (decision, reason) for the changed paths of a pull request."""
    if not paths:
        return APPLIES, "the diff is empty"
    other = sum(not is_docs_only(path) for path in paths)
    if other:
        return APPLIES, f"{other} of {len(paths)} changed files are outside the docs allowlist"
    return NOT_APPLICABLE, f"all {len(paths)} changed files are on the docs allowlist"


def changed_files(base, head):
    """Paths changed between the merge base and head."""
    for sha in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            raise ValueError("a full commit SHA is required")
    # --no-renames lists both sides of a rename: moving a script into docs/ still
    # removes the script. -z keeps unusual file names intact.
    output = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}", "--"],
        check=True, capture_output=True).stdout
    return [os.fsdecode(path) for path in output.split(b"\0") if path]


def decide(event, base, head):
    """Return (decision, reason, changed-file count or None)."""
    if event != "pull_request":
        return APPLIES, "non-PR event", None
    try:
        paths = changed_files(base, head)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        return APPLIES, f"the changed files could not be read ({type(exc).__name__})", None
    return (*classify(paths), len(paths))


def main():
    decision, reason, count = decide(os.environ.get("GITHUB_EVENT_NAME", ""),
                                     os.environ.get("BASE_SHA", ""), os.environ.get("HEAD_SHA", ""))
    print(f"self_tests={decision} ({reason})")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        stream.write(f"self_tests={decision}\nreason={reason}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write("### CI scope\n\n| Item | Value |\n|---|---|\n"
                     f"| Self-tests | {decision} |\n| Reason | {reason} |\n"
                     f"| Changed files | {'not counted' if count is None else count} |\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
