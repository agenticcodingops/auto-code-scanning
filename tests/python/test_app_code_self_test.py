"""Exercise the hosted verifier offline, including false-green regressions."""
import json
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SELF_TEST = ROOT / '.github/workflows/code-security-scan-self-test.yml'
CATEGORIES = {
    'self-test-csharp-fail-semgrep-csharp': 'csharp.security.insecure-hash-algorithm-md5',
    'self-test-csharp-pass-semgrep-csharp': None,
    'self-test-typescript-fail-semgrep-typescript': 'javascript.security.eval-detected',
}


def verifier():
    steps = yaml.safe_load(SELF_TEST.read_text())['jobs']['verify']['steps']
    script = next(s['run'] for s in steps if s.get('name') == 'Assert findings and SARIF categories')
    return compile(script.split("<<'PYTHON'\n", 1)[1].rsplit('\nPYTHON', 1)[0], str(SELF_TEST), 'exec')


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SCAN_RESULTS', json.dumps({
        name: {'result': 'success'} for name in ('csharp-fail', 'csharp-pass', 'typescript-fail')
    }))
    paths = {}
    for category, rule in CATEGORIES.items():
        folder = tmp_path / 'reports' / f'{category}-sarif'
        folder.mkdir(parents=True)
        (folder / 'semgrep.category').write_text(category + '\n')
        data = {'version': '2.1.0', 'runs': [{
            'tool': {'driver': {'name': 'Semgrep'}},
            'invocations': [{'executionSuccessful': True}],
            'results': [{'ruleId': rule}] if rule else [],
        }]}
        report = folder / 'semgrep.sarif'
        report.write_text(json.dumps(data))
        paths[category] = report
    return paths


@pytest.mark.parametrize('driver', ['Semgrep', 'Semgrep OSS'])
def test_verifier_accepts_expected_reports(reports, driver):
    for report in reports.values():
        data = json.loads(report.read_text())
        data['runs'][0]['tool']['driver']['name'] = driver
        report.write_text(json.dumps(data))
    exec(verifier(), {})


@pytest.mark.parametrize('fault', [
    'empty-fail', 'dirty-pass', 'wrong-rule', 'wrong-category', 'missing-report',
    'invalid-json', 'no-runs', 'wrong-tool', 'scanner-error', 'error-notification', 'failed-job',
])
def test_verifier_rejects_bad_reports(reports, monkeypatch, fault):
    failed = reports['self-test-csharp-fail-semgrep-csharp']
    clean = reports['self-test-csharp-pass-semgrep-csharp']
    target = clean if fault == 'dirty-pass' else failed
    data = json.loads(target.read_text())
    run = data['runs'][0]
    if fault == 'empty-fail':
        run['results'] = []
    elif fault == 'dirty-pass':
        run['results'] = [{'ruleId': 'unexpected-finding'}]
    elif fault == 'wrong-rule':
        run['results'] = [{'ruleId': 'unrelated-rule'}]
    elif fault == 'wrong-category':
        target.with_suffix('.category').write_text('wrong-category')
    elif fault == 'missing-report':
        target.unlink()
    elif fault == 'invalid-json':
        target.write_text('{')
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
        target.write_text(json.dumps(data))
    with pytest.raises((AssertionError, ValueError)):
        exec(verifier(), {})


def test_calls_scan_existing_files_serially_and_share_upload_category():
    jobs = yaml.safe_load(SELF_TEST.read_text())['jobs']
    assert jobs['csharp-pass']['needs'] == 'csharp-fail'
    assert jobs['typescript-fail']['needs'] == 'csharp-pass'
    for name in ('csharp-fail', 'csharp-pass', 'typescript-fail'):
        assert (ROOT / jobs[name]['with']['scan-directory']).is_file()
        assert jobs[name]['with']['severity'] == ''
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text())
    steps = {s.get('name'): s for s in workflow['jobs']['semgrep']['steps']}
    category = steps['Record SARIF category']
    assert category['id'] == 'category'
    assert '"${CATEGORY}"' in category['run'] and '"$GITHUB_OUTPUT"' in category['run']
    assert steps['Upload SARIF (distinct category)']['with']['category'] == '${{ steps.category.outputs.value }}'
