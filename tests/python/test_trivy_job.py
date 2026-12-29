"""A pull request cannot supply an input of the Trivy job through a file in its checkout."""
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from .test_autofix_file_guard import bash_executable
from .tool_helpers import application

ROOT = Path(__file__).resolve().parents[2]
JOB = yaml.safe_load((ROOT / '.github/workflows/reusable-scan.yml').read_text(encoding='utf-8'))['jobs']['scan-trivy']
STEPS = {step['name']: step for step in JOB['steps']}
SCANS = [step for step in JOB['steps'] if step.get('uses', '').startswith('aquasecurity/trivy-action@')]


def test_the_checks_come_from_a_cache_outside_the_checkout():
    """Trivy uses the checks that it finds in its cache, and by default the action keeps that cache in the checkout."""
    cache = '${{ runner.temp }}/trivy-cache'
    assert len(SCANS) == 4 and {step['with'].get('cache-dir') for step in SCANS} == {cache}
    assert STEPS['Report findings that inline ignores hide from Trivy']['env']['TRIVY_CACHE_DIR'] == cache
    assert '--cache-dir "${RUNNER_TEMP}/trivy-cache"' in STEPS['Show Trivy version']['run']
    assert '.cache/trivy' not in str(JOB)
    assert {step['with'].get('cache') for step in SCANS} == {'false'}, 'the action keeps no cache between runs'


def test_the_log_of_the_scan_that_writes_the_report_is_kept(tmp_path):
    steps = [step['name'] for step in JOB['steps']]
    prepare, scan = 'Prepare the scan log', 'Run Trivy IaC scanner'
    assert steps.index(scan) == steps.index(prepare) + 1 and STEPS[scan]['with']['format'] == 'json'
    assert STEPS[scan]['env']['TRIVY_CMD'] == '${{ runner.temp }}/trivy-with-log'
    assert [step['name'] for step in SCANS if 'TRIVY_CMD' in step.get('env', {})] == [scan]
    review = STEPS['Report findings that inline ignores hide from Trivy']
    assert review['env']['SCAN_LOG_DIR'] == '${{ runner.temp }}/scan-logs'
    if sys.platform == 'win32':
        pytest.skip('the program that keeps the log runs on the Linux runner')
    application(tmp_path / 'bin', 'trivy', "import sys\nprint(sys.argv[1:])\nprint('the log', file=sys.stderr)\nsys.exit(3)\n")
    environment = dict(os.environ, RUNNER_TEMP=str(tmp_path), PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    subprocess.run(['bash', '-c', STEPS[prepare]['run']], check=True, env=environment)
    result = subprocess.run([tmp_path / 'trivy-with-log', 'config', 'a b'], env=environment, capture_output=True, text=True)
    assert (result.returncode, result.stderr) == (3, 'the log\n')
    assert result.stdout == "['config', 'a b', '--quiet=false']\n"
    assert (tmp_path / 'scan-logs/trivy.log').read_text(encoding='utf-8') == 'the log\n'


def test_the_job_has_time_for_the_added_scans():
    assert JOB['timeout-minutes'] == 40
    assert '40 minutes' in (ROOT / 'docs/REUSABLE-WORKFLOWS.md').read_text(encoding='utf-8')


def test_a_link_with_the_name_of_a_job_file_does_not_change_another_file(tmp_path):
    """The job writes these files into the checkout. A write through a committed link would empty its target."""
    names = {'trivyignores', 'trivy_envs.txt', *(step['with']['output'] for step in SCANS)}
    source = tmp_path / 'main.tf'
    source.write_text('resource', encoding='utf-8')
    for name in names:
        (tmp_path / name).symlink_to('main.tf')
    subprocess.run([bash_executable(), '-c', STEPS['Clear previous report paths']['run']], cwd=tmp_path, check=True)
    for name in names:
        (tmp_path / name).write_text('', encoding='utf-8')
    assert source.read_text(encoding='utf-8') == 'resource'
