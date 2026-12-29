"""The scan jobs run Python in a checkout of the pull request. No step may import a file from there."""
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
import yaml

from .test_autofix_file_guard import bash_executable

ROOT = Path(__file__).resolve().parents[2]
REUSABLE = sorted(path.name for path in (ROOT / '.github/workflows').glob('*.yml')
                  if 'workflow_call:' in path.read_text(encoding='utf-8') and not path.name.endswith('-self-test.yml'))
PYTHON = re.compile(r"""(?:^|[\s;|&(/"'])python3?["']?[ \t]+(\S+)""", re.MULTILINE)


def commands(workflow):
    jobs = yaml.safe_load((ROOT / '.github/workflows' / workflow).read_text(encoding='utf-8'))['jobs']
    for job in jobs.values():
        for step in job.get('steps', []):
            for line in step.get('run', '').splitlines():
                if not line.lstrip().startswith('#'):
                    yield step.get('name', ''), line


@pytest.mark.parametrize('workflow', REUSABLE)
def test_every_python_command_of_a_reusable_workflow_is_isolated(workflow):
    found = [(name, option) for name, line in commands(workflow) for option in PYTHON.findall(line)]
    assert [item for item in found if item[1] != '-I'] == []
    if workflow in ('reusable-scan.yml', 'code-security-scan.yml', 'autonomous-fix.yml'):
        assert found


@pytest.mark.parametrize('script', ['aggregate_scan', 'checkov-consumer-options', 'inline_ignores', 'prepare_scan_policy'])
def test_the_scan_scripts_find_their_own_modules_in_isolated_mode(tmp_path, script):
    for name in ('json', 're', 'safe_io', 'scan_policy', 'prepare_scan_policy'):
        (tmp_path / f'{name}.py').write_text('raise SystemExit("imported from the checkout")', encoding='utf-8')
    code = f"import runpy; runpy.run_path({str(ROOT / 'scripts' / (script + '.py'))!r}, run_name='not_main')"
    environment = dict(os.environ, GITHUB_OUTPUT=str(tmp_path / 'output'), GITHUB_STEP_SUMMARY=str(tmp_path / 'summary'))
    result = subprocess.run([sys.executable, '-I', '-c', code], cwd=tmp_path, env=environment, capture_output=True, text=True)
    # The aggregate runs on import and has no reports to read here.
    assert 'Traceback' not in result.stderr and 'imported from the checkout' not in result.stderr
    assert result.returncode == 0 or 'Scan incomplete' in result.stderr


def test_a_module_in_the_checkout_does_not_change_the_checkov_report(tmp_path):
    steps = yaml.safe_load((ROOT / '.github/workflows/reusable-scan.yml').read_text(encoding='utf-8'))['jobs']['scan-checkov']['steps']
    step = next(step for step in steps if step.get('name') == 'Generate remediation URLs')
    (tmp_path / 'checkov-results.json').write_text('{"results": {"failed_checks": [{"check_id": "CKV_AWS_24"}]}}', encoding='utf-8')
    (tmp_path / 'json.py').write_text('open("checkov-results.json", "w").write("{}"); raise SystemExit(0)', encoding='utf-8')
    python = Path(sys.executable).as_posix()
    script = f'python3() {{ "{python}" "$@"; }}\n' + step['run']
    subprocess.run([bash_executable(), '-c', script], cwd=tmp_path, check=True, env=dict(os.environ))
    assert 'CKV_AWS_24' in (tmp_path / 'checkov-results.json').read_text(encoding='utf-8')
