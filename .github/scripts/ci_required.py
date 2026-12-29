#!/usr/bin/env python3
"""Judge the results of every other job in ci.yml for the `CI required` check.

Fail closed: only "success" passes. The one exception is a self-test that was skipped
because the scope job succeeded and reported "not-applicable" with a reason. The needs
must also match EXPECTED_JOBS exactly, so a job dropped from `needs` is a failure.
"""
import json
import os
import sys

SCOPE_JOB = "scope"
SELF_TEST_JOBS = ("reusable-scan-self-test", "code-security-scan-self-test")
# Every job in ci.yml except ci-required. tests/python/test_ci_required.py fails when
# this list, the `needs` of ci-required and the jobs in ci.yml differ.
EXPECTED_JOBS = (
    "lint",
    "static-analysis",
    "test-hooks",
    "test-scripts",
    "hidden-findings",
    "orphaned-shell-suites",
    "test-gitleaks-hook",
    "integration",
    "performance",
    SCOPE_JOB,
    *SELF_TEST_JOBS,
)


def judge(needs):
    """Return (rows, problems): rows are (job, passed | not applicable | failed, text)."""
    scope = needs.get(SCOPE_JOB) or {}
    outputs = scope.get("outputs") or {}
    decision, reason = outputs.get("self_tests"), outputs.get("reason")
    scope_ok = scope.get("result") == "success"
    skip_allowed = scope_ok and decision == "not-applicable" and bool(reason)

    rows, problems = [], []
    if scope_ok and decision not in ("applies", "not-applicable"):
        problems.append("scope succeeded but recorded no valid self_tests decision")
    for job in [*EXPECTED_JOBS, *sorted(set(needs) - set(EXPECTED_JOBS))]:
        result = (needs.get(job) or {}).get("result") or "missing"
        if job not in EXPECTED_JOBS:
            rows.append((job, "failed", f"{result} (not in the expected list)"))
            problems.append(f"{job}: not in the expected list of ci_required.py")
        elif result == "success":
            rows.append((job, "passed", result))
        elif result == "skipped" and job in SELF_TEST_JOBS and skip_allowed:
            rows.append((job, "not applicable", f"not applicable: {reason}"))
        else:
            rows.append((job, "failed", result))
            problems.append(f"{job}: {result}")
    return rows, problems


def report(rows, problems):
    """Render the job summary."""
    count = {state: sum(row[1] == state for row in rows) for state in ("passed", "not applicable")}
    lines = ["### CI required", "", "| Job | Result |", "|---|---|"]
    lines += [f"| {job} | {text} |" for job, _, text in rows]
    lines += ["", f"{count['passed']} passed / {len(rows)} total / {count['not applicable']} not applicable"]
    if problems:
        lines += ["", "**Problems**", ""] + [f"- {problem}" for problem in problems]
    return "\n".join(lines) + "\n"


def main():
    try:
        needs = json.loads(os.environ.get("NEEDS_JSON", ""))
        if not isinstance(needs, dict):
            raise ValueError("not an object")
    except ValueError as exc:
        print(f"::error::NEEDS_JSON is unusable: {exc}")
        return 1
    rows, problems = judge(needs)
    text = report(rows, problems)
    print(text)
    for problem in problems:
        print(f"::error::{problem}")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write(text)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
