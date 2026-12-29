"""`CI required` fails closed, and every job in ci.yml is wired into it."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
SCRIPT = ROOT / ".github/scripts/ci_required.py"
spec = importlib.util.spec_from_file_location("ci_required", SCRIPT)
ci_required = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_required)

SELF_TESTS = ("reusable-scan-self-test", "code-security-scan-self-test")
ORDINARY = [job for job in ci_required.EXPECTED_JOBS if job not in (*SELF_TESTS, "scope")]


def make_needs(decision="applies", self_tests="success", **results):
    needs = {job: {"result": "success", "outputs": {}} for job in ci_required.EXPECTED_JOBS}
    needs["scope"]["outputs"] = {"self_tests": decision, "reason": "a recorded reason"}
    for job in SELF_TESTS:
        needs[job]["result"] = self_tests
    for job, result in results.items():
        needs[job.replace("_", "-")]["result"] = result
    return needs


def run(tmp_path, needs):
    """Run the script as the workflow does; return its exit code and its summary."""
    summary = tmp_path / "summary.md"
    summary.touch()
    raw = needs if isinstance(needs, str) else json.dumps(needs)
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True,
                          env=dict(os.environ, NEEDS_JSON=raw, GITHUB_STEP_SUMMARY=str(summary)))
    return done.returncode, summary.read_text(encoding="utf-8")


def test_all_success_passes(tmp_path):
    code, summary = run(tmp_path, make_needs())
    assert code == 0
    assert "12 passed / 12 total / 0 not applicable" in summary
    assert all(f"| {job} | success |" in summary for job in ci_required.EXPECTED_JOBS)


def test_self_tests_skipped_as_not_applicable_pass(tmp_path):
    code, summary = run(tmp_path, make_needs("not-applicable", "skipped"))
    assert code == 0
    assert "10 passed / 12 total / 2 not applicable" in summary
    assert "| reusable-scan-self-test | not applicable: a recorded reason |" in summary


@pytest.mark.parametrize("job", ci_required.EXPECTED_JOBS)
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", "", None, "neutral"])
def test_any_other_result_fails(tmp_path, job, result):
    needs = make_needs()
    needs[job]["result"] = result
    code, summary = run(tmp_path, needs)
    assert code == 1
    assert f"- {job}: {result or 'missing'}" in summary


@pytest.mark.parametrize("job", ORDINARY)
def test_not_applicable_never_excuses_an_ordinary_job(tmp_path, job):
    needs = make_needs("not-applicable", "skipped")
    needs[job]["result"] = "skipped"
    assert run(tmp_path, needs)[0] == 1


@pytest.mark.parametrize("result", ["failure", "cancelled"])
def test_not_applicable_excuses_only_a_skip(tmp_path, result):
    assert run(tmp_path, make_needs("not-applicable", result))[0] == 1


def test_self_tests_skipped_while_scope_applies_fail(tmp_path):
    assert run(tmp_path, make_needs("applies", "skipped"))[0] == 1


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
@pytest.mark.parametrize("self_tests", ["success", "skipped"])
def test_scope_must_succeed(tmp_path, result, self_tests):
    # Outputs written before the scope job failed must not excuse anything.
    code, summary = run(tmp_path, make_needs("not-applicable", self_tests, scope=result))
    assert code == 1
    assert "0 not applicable" in summary


@pytest.mark.parametrize("outputs", [
    {}, None, {"self_tests": "", "reason": "x"}, {"self_tests": "NOT-APPLICABLE", "reason": "x"},
    {"self_tests": "not-applicable"}, {"self_tests": "not-applicable", "reason": ""},
])
def test_a_skip_needs_an_exact_decision_and_a_reason(tmp_path, outputs):
    needs = make_needs("not-applicable", "skipped")
    needs["scope"]["outputs"] = outputs
    assert run(tmp_path, needs)[0] == 1


def test_scope_without_a_decision_fails_even_if_all_succeed(tmp_path):
    needs = make_needs()
    needs["scope"]["outputs"] = {}
    assert run(tmp_path, needs)[0] == 1


@pytest.mark.parametrize("job", ci_required.EXPECTED_JOBS)
def test_missing_job_fails(tmp_path, job):
    needs = make_needs()
    del needs[job]
    code, summary = run(tmp_path, needs)
    assert code == 1
    assert f"| {job} | missing |" in summary


def test_extra_job_fails(tmp_path):
    needs = make_needs()
    needs["new-job"] = {"result": "success", "outputs": {}}
    code, summary = run(tmp_path, needs)
    assert code == 1
    assert "12 passed / 13 total" in summary


@pytest.mark.parametrize("raw", ["", "{", "[]", "null", "{}"])
def test_unusable_needs_fail(tmp_path, raw):
    assert run(tmp_path, raw)[0] == 1


# ---- Wiring of ci.yml ----

def workflow(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    data["on"] = data.pop(True)  # PyYAML reads the key `on` as a boolean.
    return data


def called_workflows(ci):
    """The workflow files in this repository that ci.yml calls, as {file name: content}."""
    uses = [job.get("uses", "") for job in ci["jobs"].values()]
    return {Path(ref).name: workflow(Path(ref).name) for ref in uses if ref.startswith("./")}


def tolerated_failures(name, data):
    """Where a workflow sets continue-on-error: GitHub then reports the failure as a success."""
    found = []
    for job_id, job in data["jobs"].items():
        if "continue-on-error" in job:
            found.append(f"continue-on-error: {name} {job_id}")
        for number, step in enumerate(job.get("steps", []), 1):
            if "continue-on-error" in step:
                found.append(f"continue-on-error: {name} {job_id} step {number}")
    return found


def wiring_problems(ci, called):
    """Everything that would let a job in ci.yml escape the aggregate, or fail unseen."""
    jobs = ci["jobs"]
    problems = []
    aggregate = jobs.get("ci-required", {})
    others = set(jobs) - {"ci-required"}
    if aggregate.get("name") != "CI required":
        problems.append("name")
    if aggregate.get("if") != "always()":
        problems.append("if")
    if set(aggregate.get("needs", [])) != others:
        problems.append("needs")
    if set(ci_required.EXPECTED_JOBS) != others:
        problems.append("expected list")
    for name, data in {"ci.yml": ci, **called}.items():
        problems += tolerated_failures(name, data)
    return problems


def test_every_ci_job_is_wired_into_the_aggregate():
    ci = workflow("ci.yml")
    called = called_workflows(ci)
    assert set(called) == {f"{name}.yml" for name in SELF_TESTS}
    assert wiring_problems(ci, called) == []


def test_drift_guard_catches_planted_faults():
    ci = workflow("ci.yml")

    def broken(edit):
        copied = copy.deepcopy(ci)
        edit(copied["jobs"])
        return wiring_problems(copied, {})

    # A new job that the aggregate does not need, then one in `needs` but not in the script.
    assert broken(lambda jobs: jobs.update(planted={})) == ["needs", "expected list"]

    def half_wired(jobs):
        jobs["planted"] = {}
        jobs["ci-required"]["needs"].append("planted")
    assert broken(half_wired) == ["expected list"]
    for job in ci_required.EXPECTED_JOBS:
        assert broken(lambda jobs: jobs["ci-required"]["needs"].remove(job)) == ["needs"]
    assert broken(lambda jobs: jobs["ci-required"].update({"if": "success()"})) == ["if"]


@pytest.mark.parametrize("name", ["ci.yml", *(f"{name}.yml" for name in SELF_TESTS)])
def test_drift_guard_catches_continue_on_error_everywhere(name):
    ci = workflow("ci.yml")
    files = {"ci.yml": ci, **called_workflows(ci)}

    def problems_with(job_id, step=None):
        planted = copy.deepcopy(files)
        job = planted[name]["jobs"][job_id]
        (job if step is None else job["steps"][step]).update({"continue-on-error": True})
        return wiring_problems(planted.pop("ci.yml"), planted)

    # Every job and every step of the file, one at a time.
    for job_id, job in files[name]["jobs"].items():
        assert problems_with(job_id) == [f"continue-on-error: {name} {job_id}"]
        for step in range(len(job.get("steps", []))):
            assert problems_with(job_id, step) == [f"continue-on-error: {name} {job_id} step {step + 1}"]


def test_aggregate_runs_the_judge_on_every_need():
    job = workflow("ci.yml")["jobs"]["ci-required"]
    assert job["permissions"] == {"contents": "read"}
    judge = [step for step in job["steps"] if "ci_required.py" in step.get("run", "")]
    assert len(judge) == 1
    assert judge[0]["env"] == {"NEEDS_JSON": "${{ toJSON(needs) }}"}
    assert not any("if" in step or "continue-on-error" in step for step in job["steps"])


def test_scope_and_self_test_jobs():
    jobs = workflow("ci.yml")["jobs"]
    scope = jobs["scope"]
    assert scope["name"] == "CI scope"
    assert "if" not in scope
    assert set(scope["outputs"]) == {"self_tests", "reason"}
    assert scope["steps"][0]["with"] == {"fetch-depth": 0, "persist-credentials": False}
    for name in SELF_TESTS:
        assert jobs[name]["uses"] == f"./.github/workflows/{name}.yml"
    first, second = (jobs[name] for name in SELF_TESTS)
    assert first["needs"] == "scope"
    assert first["if"] == "needs.scope.outputs.self_tests == 'applies'"
    # Serialized, because both callees share one concurrency group; the second still
    # reports when the first failed.
    assert second["needs"] == ["scope", "reusable-scan-self-test"]
    assert second["if"] == "${{ !cancelled() && needs.scope.outputs.self_tests == 'applies' }}"


def test_ci_concurrency_group_differs_from_the_called_scans():
    group = workflow("ci.yml")["concurrency"]["group"]
    for callee in ("reusable-scan.yml", "code-security-scan.yml"):
        assert workflow(callee)["concurrency"]["group"] == "${{ github.workflow }}-${{ github.ref }}"
    assert "github.workflow" not in group
    ref = "refs/heads/main"
    # GitHub compares concurrency groups without regard to case.
    assert group.replace("${{ github.ref }}", ref).lower() != f"{workflow('ci.yml')['name']}-{ref}".lower()


@pytest.mark.parametrize("name", SELF_TESTS)
def test_self_tests_run_only_when_called_or_dispatched(name):
    assert workflow(f"{name}.yml")["on"] == {"workflow_dispatch": None, "workflow_call": None}
