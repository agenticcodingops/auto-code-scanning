"""Exercise the fixture assertion CLI with scanner-shaped reports, without scanners."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/assert-expected-findings.py"
REPORTS = [
    ("trivy", {"Results": [{"Misconfigurations": [{"ID": "AWS-0104"}]}]}, "AWS-0104"),
    ("trivy", {"Results": [{"Secrets": [{"RuleID": "github-pat"}]}]}, "github-pat"),
    ("checkov", {"results": {"failed_checks": [{"check_id": "CKV_AWS_24"}]}}, "CKV_AWS_24"),
    # Checkov can return one object per framework; the finding need not be in the first.
    ("checkov", [{"results": {"failed_checks": []}},
                 {"results": {"failed_checks": [{"check_id": "CKV_AWS_24"}]}}], "CKV_AWS_24"),
    ("semgrep", {"results": [{"check_id": "local.planted-rule"}]}, "local.planted-rule"),
]


def run_assertion(tmp_path, scanner, report, ids):
    manifest = tmp_path / "expected.json"
    manifest.write_text(json.dumps({scanner: ids}), encoding="utf-8")
    output = tmp_path / "report.json"
    output.write_text(json.dumps(report), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(manifest), scanner, str(output)],
        capture_output=True, text=True, check=False,
    )


@pytest.mark.parametrize("scanner,report,check_id", REPORTS)
def test_present_ids_pass(tmp_path, scanner, report, check_id):
    result = run_assertion(tmp_path, scanner, report, [check_id])
    assert result.returncode == 0, result.stderr
    assert f"PASS: {scanner} reported {check_id}" in result.stdout


@pytest.mark.parametrize("scanner,report,check_id", REPORTS)
def test_unrelated_finding_cannot_satisfy_missing_id(tmp_path, scanner, report, check_id):
    result = run_assertion(tmp_path, scanner, report, [check_id, "removed-rule"])
    assert result.returncode != 0
    assert "missing expected check ID(s): removed-rule" in result.stderr
    assert "PASS:" not in result.stdout


@pytest.mark.parametrize("scanner,report", [
    ("trivy", {"Results": []}), ("trivy", {}),
    ("checkov", {"results": {"failed_checks": []}}), ("checkov", []),
    ("semgrep", {"results": []}),
])
def test_empty_reports_fail(tmp_path, scanner, report):
    result = run_assertion(tmp_path, scanner, report, ["required-rule"])
    assert result.returncode != 0
    assert "missing expected check ID(s): required-rule" in result.stderr


@pytest.mark.parametrize("ids", [[], "AWS-0104", [None], [""], [7]])
def test_empty_or_invalid_expectations_fail(tmp_path, ids):
    result = run_assertion(tmp_path, "trivy", REPORTS[0][1], ids)
    assert result.returncode != 0
    assert "expected IDs must be a nonempty list of strings" in result.stderr


def test_removing_a_finding_turns_green_assertion_red(tmp_path):
    report = {"Results": [{"Misconfigurations": [{"ID": "AWS-0104"}, {"ID": "AWS-0132"}]}]}
    expected = ["AWS-0104", "AWS-0132"]
    assert run_assertion(tmp_path, "trivy", report, expected).returncode == 0
    report["Results"][0]["Misconfigurations"].pop()
    result = run_assertion(tmp_path, "trivy", report, expected)
    assert result.returncode != 0
    assert "missing expected check ID(s): AWS-0132" in result.stderr


def test_invalid_json_fails(tmp_path):
    report = tmp_path / "invalid.json"
    report.write_text("not JSON", encoding="utf-8")
    manifest = tmp_path / "expected.json"
    manifest.write_text('{"trivy": ["AWS-0104"]}', encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(manifest), "trivy", str(report)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "cannot read trivy fixture expectation/report" in result.stderr


@pytest.mark.parametrize("cloud,status,missing", [
    ("aws", 1, False), ("azure", 1, False), ("gcp", 1, False),
    ("aws", 0, False), ("aws", 2, False), ("aws", 1, True),
])
@pytest.mark.skipif(sys.platform == "win32", reason="Exercises the ubuntu-latest Bash step; run on Linux")
def test_critical_workflow_step_checks_exit_and_cloud_manifest(tmp_path, cloud, status, missing):
    """Run the actual CI shell with a stub scanner, including the manifest path."""
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("Bash is not installed")
    root = SCRIPT.parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    step = next(step for step in workflow["jobs"]["test-hooks"]["steps"]
                if step.get("name") == "Test terraform-critical fixture fails Trivy CRITICAL scan")
    expected = json.loads((root / f"tests/fixtures/terraform-critical/{cloud}/expected.json").read_text())
    ids = [] if missing else expected["trivy"]
    report = tmp_path / "scanner.json"
    report.write_text(json.dumps({"Results": [{"Misconfigurations": [{"ID": i} for i in ids]}]}))
    script = tmp_path / "step.sh"
    # Functions intercept only the scanner and Python launcher; no Git writes or installs.
    stub = '''trivy() {
  while [ "$#" -gt 0 ]; do
    if [ "$1" = --output ]; then cp "$STUB_REPORT" "$2"; break; fi
    shift
  done
  return "$STUB_EXIT"
}
'''
    stub += f"python() {{ {shlex.quote(Path(sys.executable).as_posix())} \"$@\"; }}\n"
    script.write_text(stub + step["run"].replace("${{ matrix.cloud }}", cloud),
                      encoding="utf-8", newline="\n")
    result = subprocess.run(
        [bash, "--noprofile", "--norc", "-e", "-o", "pipefail", script.as_posix()],
        cwd=root, env={**os.environ, "RUNNER_TEMP": tmp_path.as_posix(),
                       "STUB_REPORT": report.as_posix(), "STUB_EXIT": str(status)},
        capture_output=True, text=True, check=False,
    )
    if status == 1 and not missing:
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0
        if missing:
            assert "missing expected check ID(s)" in result.stderr
        else:
            assert "ERROR:" in result.stderr
