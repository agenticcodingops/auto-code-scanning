"""The hosted Semgrep gate covers every rule severity that belongs to the requested level.

Semgrep 1.184.0 accepts rules marked LOW, MEDIUM, HIGH and CRITICAL, but its --severity option
accepts only INFO, WARNING and ERROR and matches that word exactly: --severity ERROR leaves out
HIGH and CRITICAL rules. The stub below filters in the same way.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

from .tool_helpers import application

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / 'tests/fixtures/semgrep-severity'
BY_LEVEL = {
    'INFO': {'level-info', 'level-low'},
    'WARNING': {'level-warning', 'level-medium'},
    'ERROR': {'level-error', 'level-high', 'level-critical'},
}
BY_LEVEL[''] = set().union(*BY_LEVEL.values())
STUB = '''
import json, os, pathlib, sys
arguments = sys.argv[1:]
if '--disable-nosem' not in arguments:
    sys.exit(9)
report = json.loads(pathlib.Path(os.environ['STUB_REPORT']).read_text(encoding='utf-8'))
results = report['runs'][0]['results']
if '--severity' in arguments:
    wanted = arguments[arguments.index('--severity') + 1]
    if wanted not in ('INFO', 'WARNING', 'ERROR'):
        sys.exit(2)
    results[:] = [item for item in results if item['ruleId'] == 'level-' + wanted.lower()]
if '--output' in arguments:
    pathlib.Path(arguments[arguments.index('--output') + 1]).write_text(json.dumps(report), encoding='utf-8')
sys.exit(int(os.environ.get('STUB_EXIT') or ('--error' in arguments and bool(results))))
'''


@pytest.fixture
def hosted(tmp_path):
    """Run the shipped report and gate steps as the Semgrep job does."""
    bash = shutil.which('bash')
    if not bash:
        pytest.skip('bash unavailable')
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text(encoding='utf-8'))
    steps = {step.get('name'): step for step in workflow['jobs']['semgrep']['steps']}
    application(tmp_path / 'bin', 'semgrep', STUB)
    work = tmp_path / 'work'
    work.mkdir()

    def run(severity, report=None, names=('Run Semgrep -> SARIF', 'Gate on findings'), **extra):
        source = tmp_path / 'source.sarif'
        source.write_text(json.dumps(report or json.loads((FIXTURE / 'report.sarif').read_text(encoding='utf-8'))),
                          encoding='utf-8')
        env = dict(os.environ, PATH=str(tmp_path / 'bin') + os.pathsep + os.environ['PATH'],
                   STUB_REPORT=str(source), SG_CONFIG='p/typescript', SG_SEVERITY=severity,
                   SG_LANG='typescript', SCAN_DIRECTORY='.', PYTHONUTF8='1', **extra)
        exits, output = [], ''
        for name in names:
            result = subprocess.run([bash, '-e', '-c', steps[name]['run']], cwd=work, env=env,
                                    capture_output=True, text=True, encoding='utf-8', timeout=120)
            exits.append(result.returncode)
            output += result.stdout + result.stderr
            if result.returncode:
                break
        return exits, output, work / 'semgrep-typescript.sarif'
    return run


def rules(path):
    return {item['ruleId'] for item in json.loads(path.read_text(encoding='utf-8'))['runs'][0]['results']}


def only(*rule_ids):
    report = json.loads((FIXTURE / 'report.sarif').read_text(encoding='utf-8'))
    run = report['runs'][0]
    run['results'] = [item for item in run['results'] if item['ruleId'] in rule_ids]
    return report


@pytest.mark.parametrize('severity', BY_LEVEL)
def test_report_holds_every_rule_of_the_level(hosted, severity):
    exits, output, sarif = hosted(severity)
    assert exits == [0, 1], output
    assert rules(sarif) == BY_LEVEL[severity]
    for rule in BY_LEVEL['']:
        assert (rule in output) == (rule in BY_LEVEL[severity]), output


@pytest.mark.parametrize('rule', sorted(BY_LEVEL['ERROR']))
def test_default_gate_fails_on_one_finding_of_any_error_severity(hosted, rule):
    exits, output, _ = hosted('ERROR', only(rule))
    assert exits == [0, 1], output


def test_the_report_step_alone_writes_the_filtered_report(hosted):
    """With fail-on-findings: false the gate step does not run, and the upload uses this report."""
    exits, output, sarif = hosted('ERROR', names=('Run Semgrep -> SARIF',))
    assert exits == [0], output
    assert rules(sarif) == BY_LEVEL['ERROR']


def test_default_gate_passes_with_only_lower_findings(hosted):
    exits, output, sarif = hosted('ERROR', only(*BY_LEVEL['WARNING'], *BY_LEVEL['INFO']))
    assert exits == [0, 0], output
    assert rules(sarif) == set()


def test_a_result_without_a_known_level_stays_in_the_gate(hosted):
    report = only('level-info')
    report['runs'][0]['tool']['driver']['rules'] = []
    exits, output, sarif = hosted('ERROR', report)
    assert exits == [0, 1], output
    assert rules(sarif) == {'level-info'}


def test_the_level_of_a_result_wins_over_the_level_of_its_rule(hosted):
    report = only('level-info', 'level-error')
    for result in report['runs'][0]['results']:
        result['level'] = 'error' if result['ruleId'] == 'level-info' else 'note'
    exits, output, sarif = hosted('ERROR', report)
    assert exits == [0, 1], output
    assert rules(sarif) == {'level-info'}


def test_a_result_without_details_still_fails_the_gate(hosted):
    report = only('level-error')
    report['runs'][0]['results'] = [{'ruleId': 'level-error'}]
    exits, output, _ = hosted('ERROR', report)
    assert exits == [0, 1], output
    assert '- unknown file:0 level-error:' in output


def test_the_gate_step_follows_the_fail_on_findings_input():
    workflow = yaml.safe_load((ROOT / '.github/workflows/code-security-scan.yml').read_text(encoding='utf-8'))
    gate = next(step for step in workflow['jobs']['semgrep']['steps'] if step.get('name') == 'Gate on findings')
    assert gate['if'] == 'inputs.fail-on-findings'


@pytest.mark.parametrize('severity', ['HIGH', 'CRITICAL', 'error', 'ERROR,WARNING', '--config'])
def test_other_severity_inputs_still_fail(hosted, severity):
    exits, output, _ = hosted(severity)
    assert exits == [2], output


@pytest.mark.parametrize('status', ['2', '7'])
def test_semgrep_errors_still_fail_the_job(hosted, status):
    assert hosted('ERROR', STUB_EXIT=status)[0] == [int(status)]


def test_gate_output_cannot_start_a_workflow_command(hosted):
    report = only('level-critical')
    result = report['runs'][0]['results'][0]
    result['message']['text'] = 'first\n::error::injected\r::warning::injected'
    result['locations'][0]['physicalLocation']['artifactLocation']['uri'] = '::notice::x.ts'
    exits, output, _ = hosted('ERROR', report)
    assert exits == [0, 1]
    assert 'injected' in output
    assert not any(line.lstrip().startswith('::') and 'Semgrep' not in line for line in output.splitlines())
