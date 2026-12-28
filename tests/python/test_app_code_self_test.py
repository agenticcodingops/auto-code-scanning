"""Exercise the hosted verifier offline, including false-green regressions."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/code-security-scan.yml'
SELF_TEST = ROOT / '.github/workflows/code-security-scan-self-test.yml'
CATEGORIES = {
    'self-test-csharp-fail-semgrep-csharp': 'csharp.dotnet.security.use_deprecated_cipher_algorithm.use_deprecated_cipher_algorithm',
    'self-test-csharp-pass-semgrep-csharp': None,
    'self-test-typescript-fail-semgrep-typescript': 'javascript.lang.security.detect-eval-with-expression.detect-eval-with-expression',
    'self-test-secrets-fail-semgrep-csharp': None,
    'self-test-secrets-pass-semgrep-csharp': None,
    'self-test-secrets-fail-trivy-secrets': 'github-pat',
    'self-test-secrets-pass-trivy-secrets': None,
}


def verifier():
    steps = yaml.safe_load(SELF_TEST.read_text(encoding='utf-8'))['jobs']['verify']['steps']
    script = next(s['run'] for s in steps if s.get('name') == 'Assert findings and SARIF categories')
    return compile(script.split("<<'PYTHON'\n", 1)[1].rsplit('\nPYTHON', 1)[0], str(SELF_TEST), 'exec')


def gate_verifier():
    steps = yaml.safe_load(SELF_TEST.read_text(encoding='utf-8'))['jobs']['verify']['steps']
    script = next(s['run'] for s in steps if s.get('name') == 'Assert secret gate exits')
    return compile(script.split("<<'PYTHON'\n", 1)[1].rsplit('\nPYTHON', 1)[0], str(SELF_TEST), 'exec')


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SCAN_RESULTS', json.dumps({
        name: {'result': 'success'}
        for name in ('csharp-fail', 'csharp-pass', 'typescript-fail', 'secrets-fail', 'secrets-pass')
    }))
    paths = {}
    for category, rule in CATEGORIES.items():
        folder = tmp_path / 'reports' / f'{category}-sarif'
        folder.mkdir(parents=True)
        tool = 'Trivy' if category.endswith('trivy-secrets') else 'Semgrep'
        (folder / 'report.category').write_text(category + '\n', encoding='utf-8')
        data = {'version': '2.1.0', 'runs': [{
            'tool': {'driver': {'name': tool}},
            'invocations': [{'executionSuccessful': True}],
            'results': [{'ruleId': rule}] if rule else [],
        }]}
        report = folder / 'report.sarif'
        report.write_text(json.dumps(data), encoding='utf-8')
        paths[category] = report
    return paths


@pytest.mark.parametrize('driver', ['Semgrep', 'Semgrep OSS'])
def test_verifier_accepts_expected_reports(reports, driver):
    for report in reports.values():
        data = json.loads(report.read_text(encoding='utf-8'))
        if not report.parent.name.endswith('trivy-secrets-sarif'):
            data['runs'][0]['tool']['driver']['name'] = driver
        report.write_text(json.dumps(data), encoding='utf-8')
    exec(verifier(), {})


@pytest.mark.parametrize('fault', [
    'empty-fail', 'empty-typescript-fail', 'wrong-typescript-rule',
    'dirty-pass', 'wrong-rule', 'wrong-category', 'missing-report',
    'invalid-json', 'no-runs', 'wrong-tool', 'scanner-error', 'error-notification', 'failed-job',
])
def test_verifier_rejects_bad_reports(reports, monkeypatch, fault):
    failed = reports['self-test-csharp-fail-semgrep-csharp']
    clean = reports['self-test-csharp-pass-semgrep-csharp']
    target = clean if fault == 'dirty-pass' else failed
    if fault in ('empty-typescript-fail', 'wrong-typescript-rule'):
        target = reports['self-test-typescript-fail-semgrep-typescript']
    data = json.loads(target.read_text(encoding='utf-8'))
    run = data['runs'][0]
    if fault in ('empty-fail', 'empty-typescript-fail'):
        run['results'] = []
    elif fault == 'dirty-pass':
        run['results'] = [{'ruleId': 'unexpected-finding'}]
    elif fault in ('wrong-rule', 'wrong-typescript-rule'):
        run['results'] = [{'ruleId': 'unrelated-rule'}]
    elif fault == 'wrong-category':
        target.with_suffix('.category').write_text('wrong-category', encoding='utf-8')
    elif fault == 'missing-report':
        target.unlink()
    elif fault == 'invalid-json':
        target.write_text('{', encoding='utf-8')
    elif fault == 'no-runs':
        data['runs'] = []
    elif fault == 'wrong-tool':
        run['tool']['driver']['name'] = 'another-scanner'
    elif fault == 'scanner-error':
        run['invocations'][0]['executionSuccessful'] = False
    elif fault == 'error-notification':
        run['invocations'][0]['toolExecutionNotifications'] = [{'level': 'error'}]
    elif fault == 'failed-job':
        monkeypatch.setenv('SCAN_RESULTS', '{"csharp-fail":{"result":"failure"}}')
    if fault not in ('missing-report', 'invalid-json'):
        target.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises((AssertionError, ValueError)):
        exec(verifier(), {})


def test_calls_scan_existing_files_serially_and_share_upload_category():
    jobs = yaml.safe_load(SELF_TEST.read_text(encoding='utf-8'))['jobs']
    assert jobs['csharp-pass']['needs'] == 'csharp-fail'
    assert jobs['typescript-fail']['needs'] == 'csharp-pass'
    assert jobs['secrets-fail']['needs'] == 'typescript-fail'
    assert jobs['secrets-pass']['needs'] == 'secrets-fail'
    for name in ('csharp-fail', 'csharp-pass', 'typescript-fail'):
        assert (ROOT / jobs[name]['with']['scan-directory']).is_file()
        assert jobs[name]['with']['severity'] == ''
    for name in ('csharp-fail', 'csharp-pass', 'typescript-fail', 'secrets-fail', 'secrets-pass'):
        assert jobs[name]['with']['preserve-sarif-artifact'] is True
        assert jobs[name]['with']['upload-sarif'] is False
    for name in ('secrets-fail', 'secrets-pass'):
        assert jobs[name]['with']['run-secret-scan'] is True
    assert jobs['secrets-fail']['with']['fail-on-findings'] is False
    assert jobs['secrets-pass']['with']['fail-on-findings'] is True
    assert (ROOT / jobs['secrets-fail']['with']['scan-directory']).is_file()
    assert (ROOT / jobs['secrets-pass']['with']['scan-directory']).is_dir()
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text(encoding='utf-8'))
    steps = {s.get('name'): s for s in workflow['jobs']['semgrep']['steps']}
    category = steps['Record SARIF category']
    assert category['id'] == 'category'
    assert '"${CATEGORY}"' in category['run'] and '"$GITHUB_OUTPUT"' in category['run']
    assert steps['Upload SARIF (distinct category)']['with']['category'] == '${{ steps.category.outputs.value }}'


def test_raw_reports_require_explicit_opt_in_for_both_scanners():
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text(encoding='utf-8'))
    inputs = workflow[True]['workflow_call']['inputs']  # PyYAML treats "on" as boolean.
    assert inputs['preserve-sarif-artifact']['type'] == 'boolean'
    assert inputs['preserve-sarif-artifact']['default'] is False
    for job in ('semgrep', 'secrets'):
        uploads = [s for s in workflow['jobs'][job]['steps']
                   if s.get('uses', '').startswith('actions/upload-artifact@')]
        assert len(uploads) == 1
        assert uploads[0]['if'] == 'always() && inputs.preserve-sarif-artifact'
        assert uploads[0]['with']['retention-days'] == 1
    steps = {s.get('name'): s for s in workflow['jobs']['secrets']['steps']}
    assert steps['Upload secrets SARIF (distinct category)']['with']['category'] == '${{ steps.category.outputs.value }}'


@pytest.mark.parametrize('fault', [
    'empty-fail', 'dirty-pass', 'wrong-rule', 'wrong-tool', 'failed-job', 'missing-job',
])
def test_verifier_rejects_secret_false_passes_and_infrastructure_errors(reports, monkeypatch, fault):
    failed = reports['self-test-secrets-fail-trivy-secrets']
    clean = reports['self-test-secrets-pass-trivy-secrets']
    target = clean if fault == 'dirty-pass' else failed
    data = json.loads(target.read_text(encoding='utf-8'))
    run = data['runs'][0]
    if fault == 'empty-fail':
        run['results'] = []
    elif fault == 'dirty-pass':
        run['results'] = [{'ruleId': 'github-pat'}]
    elif fault == 'wrong-rule':
        run['results'] = [{'ruleId': 'unrelated-secret'}]
    elif fault == 'wrong-tool':
        run['tool']['driver']['name'] = 'Semgrep'
    elif fault in ('failed-job', 'missing-job'):
        jobs = json.loads(os.environ['SCAN_RESULTS'])
        if fault == 'failed-job':
            jobs['secrets-fail']['result'] = 'failure'
        else:
            del jobs['secrets-fail']
        monkeypatch.setenv('SCAN_RESULTS', json.dumps(jobs))
    target.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(AssertionError):
        exec(verifier(), {})


@pytest.mark.parametrize('exits', [(1, 0), (0, 0), (2, 0), (1, 1), (1, 2)])
def test_secret_gate_verifier_checks_exact_script_targets_and_exits(monkeypatch, exits):
    monkeypatch.chdir(ROOT)
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text(encoding='utf-8'))
    step = next(s for s in workflow['jobs']['secrets']['steps']
                if s.get('name') == 'Gate on secret findings')
    jobs = yaml.safe_load(SELF_TEST.read_text(encoding='utf-8'))['jobs']
    calls = []

    def run(command, **kwargs):
        job = ('secrets-fail', 'secrets-pass')[len(calls)]
        assert command == ['bash', '-e', '-c', step['run']]
        assert kwargs['env']['SCAN_DIRECTORY'] == jobs[job]['with']['scan-directory']
        assert kwargs['capture_output'] and kwargs['timeout'] == 120
        calls.append(job)
        return subprocess.CompletedProcess(command, exits[len(calls) - 1], '', '')

    monkeypatch.setattr(subprocess, 'run', run)
    if exits == (1, 0):
        exec(gate_verifier(), {})
        assert calls == ['secrets-fail', 'secrets-pass']
    else:
        with pytest.raises(AssertionError):
            exec(gate_verifier(), {})


@pytest.mark.parametrize('job', ['semgrep', 'secrets'])
def test_category_is_recorded_even_after_scan_failure(job):
    steps = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs'][job]['steps']
    category = next(s for s in steps if s.get('id') == 'category')
    assert category['if'] == 'always()'
    assert '${{' not in category['run']
    upload = next(s for s in steps if s.get('uses', '').startswith('github/codeql-action/upload-sarif@'))
    assert 'always()' in upload['if']
    assert upload['with']['category'] == '${{ steps.category.outputs.value }}'
    assert steps.index(category) < steps.index(upload)


def validation_step(job):
    steps = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs'][job]['steps']
    return next(s for s in steps if s.get('name') == 'Validate scan directory')


@pytest.mark.parametrize('job', ['semgrep', 'secrets'])
@pytest.mark.parametrize('target', [
    '', '--config=evil.yaml', '-input', '../outside', 'src/../safe',
    '/etc', 'C:/outside', 'C:outside', '//server/share', r'src\..\outside',
    'safe\nother', 'safe\rother', 'safe\tother', 'missing',
    'escape', 'escape-file',
    '.', 'safe', './safe', 'safe/source.cs', 'space dir', 'safe..name',
])
def test_scan_directory_validation_rejects_unsafe_targets_and_accepts_files_and_directories(
    tmp_path, job, target,
):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    (workspace / 'safe').mkdir()
    (workspace / 'safe/source.cs').write_text('source', encoding='utf-8')
    (workspace / 'space dir').mkdir()
    (workspace / 'safe..name').mkdir()
    if target.startswith('escape'):
        outside = tmp_path / 'outside'
        outside.mkdir()
        (outside / 'source.cs').write_text('source', encoding='utf-8')
        try:
            (workspace / 'escape').symlink_to(outside, target_is_directory=True)
            (workspace / 'escape-file').symlink_to(outside / 'source.cs')
        except OSError as exc:
            pytest.skip(f'Symlinks unavailable: {exc}')
    step = validation_step(job)
    assert step['env']['SCAN_DIRECTORY'] == '${{ inputs.scan-directory }}'
    assert '${{' not in step['run']
    script = step['run'].split("<<'PY'\n", 1)[1].rsplit('\nPY', 1)[0]
    result = subprocess.run(
        [sys.executable, '-I', '-c', script], cwd=workspace,
        env=dict(os.environ, SCAN_DIRECTORY=target, GITHUB_WORKSPACE=str(workspace)),
        capture_output=True, text=True, timeout=10,
    )
    valid = target in ('.', 'safe', './safe', 'safe/source.cs', 'space dir', 'safe..name')
    assert (result.returncode == 0) is valid, (target, result.stdout, result.stderr)


@pytest.mark.parametrize('job,command', [('semgrep', 'semgrep scan'), ('secrets', 'trivy fs')])
def test_scan_directory_validation_precedes_every_use_and_targets_follow_option_separator(job, command):
    steps = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs'][job]['steps']
    validation = validation_step(job)
    scans = [s for s in steps if command in s.get('run', '')]
    if job == 'semgrep':
        assert len(scans) == 1  # The gate reads the report of this scan and starts no other.
        gate = next(s for s in steps if s.get('name') == 'Gate on findings')
        assert 'semgrep-${SG_LANG}.sarif' in gate['run'] and 'semgrep-${SG_LANG}.sarif' in scans[0]['run']
    else:
        assert len(scans) == 2  # Report and findings gate must use the same safe target.
    for step in scans:
        assert steps.index(validation) < steps.index(step)
        assert step['env']['SCAN_DIRECTORY'] == '${{ inputs.scan-directory }}'
        assert '-- "${SCAN_DIRECTORY}"' in step['run']
    assert validation_step('semgrep')['run'] == validation_step('secrets')['run']


def test_self_test_callers_stay_local_and_checkouts_drop_credentials():
    jobs = yaml.safe_load(SELF_TEST.read_text(encoding='utf-8'))['jobs']
    calls = [job for job in jobs.values() if 'uses' in job]
    assert len(calls) == 5
    assert all(job['uses'] == './.github/workflows/code-security-scan.yml' for job in calls)
    for workflow in (SELF_TEST, ROOT / '.github/workflows/ci.yml'):
        for job in yaml.safe_load(workflow.read_text(encoding='utf-8'))['jobs'].values():
            for step in job.get('steps', []):
                if step.get('uses', '').startswith('actions/checkout@'):
                    assert step.get('with', {}).get('persist-credentials') is False
