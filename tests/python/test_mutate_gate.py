"""The pass/fail rule of the weekly mutation run, and the workflow that applies it."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from . import mutate_gate

ROOT = Path(__file__).resolve().parents[2]
FIRST = {"function": "f", "diff": [" x = 1", "-    y = a", "+    y = b"]}
SECOND = {"function": "g", "diff": ["-    return True", "+    return False"]}
RECORDED = {"gate": {"total": 10, "timeouts": 1, "accepted": [{**FIRST, "reason": "no difference"}]}}


def mutant(entry, status="survived", number=1):
    return dict(entry, id=f"m.x_{entry['function']}__mutmut_{number}", status=status)


def result(total=10, undetected=(mutant(FIRST),), **counts):
    return dict(total=total, undetected=list(undetected), counts=counts or {"killed": total - len(undetected)})


def judged(run):
    return mutate_gate.judge("gate", run, RECORDED)


def test_the_recorded_run_passes():
    ok, message = judged(result(killed=8, timeout=1, survived=1))
    assert ok, message


def test_a_renumbered_survivor_is_still_the_accepted_one():
    assert judged(result(undetected=[mutant(FIRST, number=7)]))[0]


@pytest.mark.parametrize("total", [9, 11, 100])
def test_another_number_of_mutants_fails(total):
    ok, message = judged(result(total=total))
    assert not ok and f"{total} mutants, recorded 10" in message


def test_a_swapped_survivor_fails_at_the_same_score():
    ok, message = judged(result(undetected=[mutant(SECOND)]))
    assert not ok
    assert "not accepted, survived: m.x_g__mutmut_1" in message
    assert "no longer survives, remove it: f: -    y = a | +    y = b" in message


def test_the_same_diff_in_another_function_is_not_accepted():
    assert not judged(result(undetected=[mutant(dict(FIRST, function="g"))]))[0]


def test_one_acceptance_covers_one_mutant():
    assert not judged(result(undetected=[mutant(FIRST), mutant(FIRST, number=2)]))[0]


def test_a_killed_accepted_survivor_is_reported():
    ok, message = judged(result(undetected=[]))
    assert not ok and "no longer survives" in message


@pytest.mark.parametrize("status", ["no tests", "segfault", "not checked", "exit 2"])
def test_an_accepted_mutant_must_have_survived(status):
    assert not judged(result(undetected=[mutant(FIRST, status)]))[0]


def test_more_timeouts_than_recorded_fail():
    ok, message = judged(result(killed=7, timeout=2, survived=1))
    assert not ok and "2 mutants time out when run alone, recorded 1" in message


def test_all_mutants_timed_out_fails():
    baseline = {"gate": {"total": 10, "timeouts": 0, "accepted": []}}  # no survivor, so only the timeouts differ
    assert not mutate_gate.judge("gate", result(undetected=[], timeout=10), baseline)[0]


@pytest.mark.parametrize("counts", [{"not checked": 10}, {"skipped": 10}])
def test_a_run_in_which_nothing_ran_fails(counts):
    ok, message = judged(result(**counts))
    assert not ok and "no mutant ran" in message


def test_no_mutants_fails():
    assert not judged(result(total=0, undetected=[]))[0]


@pytest.mark.parametrize("baseline", [{}, {"gate": {"total": 0, "timeouts": 0, "accepted": []}},
                                      {"gate": {"total": 10, "detected": 10}}])
def test_a_target_without_a_recorded_score_fails(baseline):
    assert mutate_gate.judge("gate", result(), baseline)[0] is False


@pytest.mark.parametrize("first, commands", [
    ({"a": 1, "b": 0}, [["run"]]),
    ({"a": 36, "b": 1, "c": 24}, [["run"], ["run", "--max-children", "1", "a", "c"]]),
])
def test_a_timed_out_mutant_is_run_again_alone(tmp_path, monkeypatch, first, commands):
    meta, seen = tmp_path / "gate.meta", []

    def mutmut(work, *arguments):
        seen.append(list(arguments))
        codes = first if len(seen) == 1 else {**first, "a": 1}  # alone, `a` turns out to be an ordinary kill
        meta.write_text(json.dumps({"exit_code_by_key": codes}), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(mutate_gate, "mutmut", mutmut)
    statuses = mutate_gate.run_and_settle(tmp_path, meta)
    assert seen == commands
    assert statuses["a"] == "killed"


def test_a_diff_keeps_no_line_numbers(tmp_path, monkeypatch):
    shown = "# m.x_f__mutmut_1: survived\n--- a.py\n+++ a.py\n@@ -2,3 +2,3 @@\n x\n-y\n+z\n"
    monkeypatch.setattr(mutate_gate, "mutmut",
                        lambda work, *arguments: SimpleNamespace(returncode=0, stdout=shown, stderr=""))
    assert mutate_gate.mutant_diff(tmp_path, "m.x_f__mutmut_1") == [" x", "-y", "+z"]


@pytest.fixture
def run_gate(tmp_path, monkeypatch):
    """Run main() for two small targets. `codes` holds the exit codes of each target's mutants."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({name: {"total": 2, "timeouts": 0, "accepted": []} for name in ("one", "two")}),
                        encoding="utf-8")
    monkeypatch.setattr(mutate_gate, "BASELINE", baseline)
    monkeypatch.setattr(mutate_gate, "TARGETS", {"one": {"module": "one"}, "two": {"module": "two"}})
    monkeypatch.setattr(mutate_gate, "prepare", lambda work, target: (work / "target").write_text(target["module"], encoding="utf-8"))

    def run(codes, run_exit=0, show_exit=0, write_meta=True):
        def mutmut(work, *arguments):
            if arguments[0] == "show":
                return SimpleNamespace(returncode=show_exit, stdout="@@ -1 +1 @@\n-x\n+y\n", stderr="")
            module = (work / "target").read_text(encoding="utf-8")
            meta = work / "mutants" / "src" / f"{module}.py.meta"
            meta.parent.mkdir(parents=True, exist_ok=True)
            if write_meta:
                keys = {f"{module}.x_f__mutmut_{number}": code for number, code in enumerate(codes[module], 1)}
                meta.write_text(json.dumps({"exit_code_by_key": keys}), encoding="utf-8")
            return SimpleNamespace(returncode=run_exit, stdout="", stderr="")

        monkeypatch.setattr(mutate_gate, "mutmut", mutmut)
        return mutate_gate.main(["mutate_gate.py"])

    return run


@pytest.mark.parametrize("one, two, status", [
    ([1, 1], [1, 1], 0),
    ([0, 1], [1, 1], 1),    # a failure in the first target is not lost when the second one passes
    ([1, 1], [1, 0], 1),
    ([1, 1], [1, 35], 1),   # an exit code that mutmut does not name
    ([1, 1], [1, -11], 1),  # a crash
    ([1, 1], [1, 33], 1),   # no test reaches the mutant
])
def test_the_exit_status_covers_every_target(run_gate, one, two, status):
    assert run_gate({"one": one, "two": two}) == status


@pytest.mark.parametrize("broken", [{"run_exit": 1}, {"write_meta": False}, {"show_exit": 1}])
def test_a_broken_mutmut_stops_the_run(run_gate, broken):
    with pytest.raises(RuntimeError, match="mutmut"):
        run_gate({"one": [0, 1], "two": [1, 1]}, **broken)


def test_every_target_has_a_recorded_score():
    baseline = json.loads(mutate_gate.BASELINE.read_text(encoding="utf-8"))
    assert set(baseline) == set(mutate_gate.TARGETS)
    for recorded in baseline.values():
        assert set(recorded) == {"total", "timeouts", "accepted"}
        assert all(entry["function"] and entry["diff"] and entry["reason"] for entry in recorded["accepted"])


def test_workflow_stays_off_the_pull_request_path():
    workflow = yaml.safe_load((ROOT / ".github/workflows/mutation-tests.yml").read_text(encoding="utf-8"))
    assert set(workflow[True]) == {"schedule", "workflow_dispatch"}  # YAML 1.1 reads the key `on` as true
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["mutation"]
    assert job["timeout-minutes"] and "permissions" not in job
    commands = [step["run"] for step in job["steps"] if "run" in step]
    assert "--require-hashes -r .github/requirements/mutation.txt" in commands[0]
    assert commands[1].startswith("python tests/python/mutate_gate.py")
