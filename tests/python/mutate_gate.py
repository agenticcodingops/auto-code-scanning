"""Mutation testing for the gate code (not collected by pytest; run it directly).

    python tests/python/mutate_gate.py                   # every target, compared with the baseline
    python tests/python/mutate_gate.py scan_policy       # one target
    python tests/python/mutate_gate.py --survivors       # also print each undetected mutant's diff

Needs Linux or macOS (mutmut forks) and the packages in .github/requirements/mutation.txt.

Each target runs in a throwaway copy of the checkout, so the real scripts are never changed. mutmut names a
mutant after its file path, so the script is copied to ``src/<import name>.py``: that gives the hyphenated
check-fix-allowlist.py the name the tests import it by. The copied conftest is edited to import that copy.

Only tests that import the module in this process can detect a mutant; a test that runs the script as a
subprocess runs the unchanged original. mutmut changes function bodies only, so module-level constants such as
the regular expressions in scan_policy.py are not mutated.

A mutant that times out is run again alone before it is scored, so a busy machine does not count as a detection.

A run fails when no mutant ran, or when a target differs from mutation_baseline.json: another number of mutants,
an undetected mutant that is not an accepted one, an accepted one that no longer survives, or more timeouts than
recorded. Accepted survivors are recorded by function and diff, so renumbering cannot hide a new one. The score is
(killed + timed out) / all mutants.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests" / "python" / "mutation_baseline.json"

TARGETS = {
    "check-fix-allowlist": {
        "script": "scripts/check-fix-allowlist.py",
        "module": "check_fix_allowlist",
        "tests": ["tests/python/test_check_fix_allowlist.py"],
    },
    "scan_policy": {
        "script": "scripts/scan_policy.py",
        "module": "scan_policy",
        "tests": [
            "tests/python/test_base_inline_skips.py",
            "tests/python/test_captured_output.py",
            "tests/python/test_checkov_consumer_options.py",
            "tests/python/test_real_module_skips.py",
            "tests/python/test_scan.py",
            "tests/python/test_scan_integrity.py",
            "tests/python/test_scan_policy.py",
            "tests/python/test_severity_parity.py",
            "tests/python/test_validation_targets.py::test_malformed_suppression_config_is_a_policy_error",
        ],
    },
}

# mutmut's exit codes (mutmut.stats.status_by_exit_code). Anything not listed here is not a detection.
STATUS = {0: "survived", 1: "killed", 3: "killed", 5: "no tests", 33: "no tests", 34: "skipped",
          36: "timeout", -24: "timeout", 24: "timeout", 152: "timeout", 255: "timeout",
          -11: "segfault", -9: "segfault", None: "not checked"}
DETECTED = ("killed", "timeout")

IMPORT_COPY = """
sys.path.insert(0, str(REPO_ROOT / "src"))
import {module}  # noqa: E402,F401 - the mutation copy, cached before any test imports it
"""


def copy_checkout(destination):
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            check=True, capture_output=True).stdout.decode("utf-8")
    for name in filter(None, listed.split("\0")):
        source = ROOT / name
        if not source.is_file():
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)


def prepare(work, target):
    copy_checkout(work)
    module = target["module"]
    # The sibling scripts are copied too: scan_policy loads validate-suppressions.py from beside itself.
    shutil.copytree(work / "scripts", work / "src")
    shutil.copy2(work / target["script"], work / "src" / f"{module}.py")

    conftest = work / "tests" / "python" / "conftest.py"
    text = conftest.read_text(encoding="utf-8")
    if Path(target["script"]).stem != module:  # conftest loads a hyphenated script by path; drop that load
        load = f'_import_hyphenated("{module}", "{Path(target["script"]).name}")\n'
        if load not in text:
            raise RuntimeError(f"conftest.py no longer contains: {load.strip()}")
        text = text.replace(load, "")
    anchor = "    sys.path.insert(0, str(SCRIPTS_DIR))\n"
    if anchor not in text:
        raise RuntimeError("conftest.py no longer puts SCRIPTS_DIR on sys.path the expected way")
    conftest.write_text(text.replace(anchor, anchor + IMPORT_COPY.format(module=module)), encoding="utf-8")

    missing = [test for test in target["tests"] if not (work / test.split("::")[0]).is_file()]
    if missing:
        raise RuntimeError(f"test files not found: {', '.join(missing)}")
    also_copy = sorted(path.name for path in work.iterdir())
    lines = ["[mutmut]", f"source_paths=src/{module}.py", "also_copy=", *(f"    {name}" for name in also_copy),
             "pytest_add_cli_args=", "    -p", "    no:cacheprovider",
             "pytest_add_cli_args_test_selection=", *(f"    {test}" for test in target["tests"]),
             "use_git_change_detection=false"]
    (work / "setup.cfg").write_text("\n".join(lines) + "\n", encoding="utf-8")


def mutmut(work, *arguments):
    return subprocess.run([sys.executable, "-m", "mutmut", *arguments], cwd=work, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def run_mutants(work, meta, *arguments):
    """Run mutmut and return {mutant: status} for every mutant it knows."""
    run = mutmut(work, "run", *arguments)
    if run.returncode != 0 or not meta.is_file():
        print((run.stdout + run.stderr)[-6000:])
        raise RuntimeError(f"mutmut failed with exit code {run.returncode}")
    results = json.loads(meta.read_text(encoding="utf-8"))["exit_code_by_key"]
    return {key: STATUS.get(code, f"exit {code}") for key, code in results.items()}


def run_and_settle(work, meta):
    """Run every mutant, then each one that timed out again with no other mutant beside it."""
    statuses = run_mutants(work, meta)
    timed_out = sorted(key for key, status in statuses.items() if status == "timeout")
    if timed_out:
        print(f"running {len(timed_out)} timed out mutant(s) again, one at a time", flush=True)
        statuses = run_mutants(work, meta, "--max-children", "1", *timed_out)
    return statuses


def mutant_diff(work, key):
    """The hunks of `mutmut show` without their line numbers: unchanged when the mutants are renumbered."""
    shown = mutmut(work, "show", key)
    lines = shown.stdout.rstrip().splitlines()
    first = next((number for number, line in enumerate(lines) if line.startswith("@@")), None)
    if shown.returncode != 0 or first is None:
        raise RuntimeError(f"mutmut show {key} gave no diff: {(shown.stdout + shown.stderr)[-2000:]}")
    return [line.rstrip() for line in lines[first:] if not line.startswith("@@")]


def mutate(name, show_survivors):
    target = TARGETS[name]
    with tempfile.TemporaryDirectory(prefix="mutate-gate-") as temporary:
        work = Path(temporary).resolve()
        prepare(work, target)
        statuses = run_and_settle(work, work / "mutants" / "src" / f"{target['module']}.py.meta")
        undetected = [{"id": key, "status": status, "diff": mutant_diff(work, key),
                       "function": key.split(".", 1)[1].rsplit("__mutmut_", 1)[0].removeprefix("x_")}
                      for key, status in sorted(statuses.items()) if status not in DETECTED]
    if show_survivors:
        for mutant in undetected:
            print(f"--- {mutant['id']}: {mutant['status']}", *mutant["diff"], sep="\n")
    return {"total": len(statuses), "counts": dict(Counter(statuses.values())), "undetected": undetected}


def identity(mutant):
    return mutant["function"], tuple(mutant["diff"])


def judge(name, result, baseline):
    """Return (ok, message). Every difference from the recorded run is named in the message."""
    total, counts, undetected = result["total"], result["counts"], result["undetected"]
    if total - counts.get("not checked", 0) - counts.get("skipped", 0) <= 0:
        return False, f"{name}: FAIL, no mutant ran"
    recorded = baseline.get(name)
    if not recorded or recorded.get("total", 0) <= 0 or not {"timeouts", "accepted"} <= set(recorded):
        return False, f"{name}: FAIL, no recorded score in {BASELINE.name}"
    problems = []
    if total != recorded["total"]:
        problems.append(f"{total} mutants, recorded {recorded['total']}: record the counts again")
    accepted = Counter(identity(entry) for entry in recorded["accepted"])
    for mutant in undetected:
        if mutant["status"] == "survived" and accepted[identity(mutant)] > 0:
            accepted[identity(mutant)] -= 1
        else:
            entry = json.dumps({"function": mutant["function"], "diff": mutant["diff"]})
            problems.append(f"not accepted, {mutant['status']}: {mutant['id']} {entry}")
    for function, diff in accepted.elements():
        changed = " | ".join(line for line in diff if line.startswith(("+", "-")))
        problems.append(f"accepted but no longer survives, remove it: {function}: {changed}")
    timeouts = counts.get("timeout", 0)
    if timeouts > recorded["timeouts"]:
        problems.append(f"{timeouts} mutants time out when run alone, recorded {recorded['timeouts']}")
    detected = total - len(undetected)
    message = (f"score {100 * detected / total:.2f}% ({detected}/{total}), "
               f"{timeouts} timed out (recorded {recorded['timeouts']}), "
               f"{len(undetected)} undetected (accepted {len(recorded['accepted'])})")
    if problems:
        return False, "\n  ".join([f"{name}: FAIL, {message}", *problems])
    return True, f"{name}: ok, {message}"


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("targets", nargs="*", help=f"any of: {', '.join(TARGETS)} (default: all)")
    parser.add_argument("--survivors", action="store_true", help="print the diff of every undetected mutant")
    args = parser.parse_args(argv[1:])
    unknown = [name for name in args.targets if name not in TARGETS]
    if unknown:
        parser.error(f"unknown target: {', '.join(unknown)}")
    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.is_file() else {}
    failed = False
    for name in args.targets or TARGETS:
        result = mutate(name, args.survivors)
        print(f"{name}: {result['total']} mutants, {json.dumps(result['counts'], sort_keys=True)}")
        ok, message = judge(name, result, baseline)
        print(message, flush=True)
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
