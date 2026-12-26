"""Semgrep's partial-scan errors warn; findings and every other error still block (issue 188)."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from .tool_helpers import application

ROOT = Path(__file__).resolve().parents[2]
HOOKS = [('semgrep-csharp', 'cs'), ('semgrep-typescript', 'ts')]
WARNINGS = ['PartialParsing', 'Syntax error', 'Internal matching error']


def error(kind, path, **fields):
    # Semgrep 1.x writes PartialParsing as a tagged list and the other two as plain text.
    tagged = [kind, [{'path': path, 'start': {'line': 1}, 'end': {'line': 1}}]] if kind == 'PartialParsing' else kind
    return {'code': 3, 'level': 'warn', 'type': tagged, 'path': path, 'message': 'x', **fields}


def finding(path):
    return {'check_id': 'planted', 'path': path, 'start': {'line': 1},
            'extra': {'severity': 'ERROR', 'message': 'fixture'}}


@pytest.fixture(params=['sh', 'ps1'])
def run(request, tmp_path):
    """Run a real hook against a scanner that leaves this report (None deletes the file) and exit code."""
    shell = request.param
    executable = shutil.which('bash' if shell == 'sh' else 'pwsh')
    if not executable:
        pytest.skip('Shell unavailable')

    def invoke(hook, name, report, status=0, opt_in=False):
        consumer = tmp_path / 'consumer'
        consumer.mkdir()
        subprocess.run(['git', 'init', '-q', str(consumer)], check=True)
        (consumer / name).parent.mkdir(parents=True, exist_ok=True)
        (consumer / name).write_text('x\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(consumer), 'add', '-A'], check=True)
        text = report if report is None or isinstance(report, str) else json.dumps(report)
        application(tmp_path / 'tools', 'semgrep',
                    'import pathlib, sys\n'
                    'output = pathlib.Path(sys.argv[sys.argv.index("--output") + 1])\n'
                    + ('output.unlink()\n' if text is None else f'output.write_text({text!r}, encoding="utf-8")\n')
                    + f'sys.exit({status})\n')
        env = dict(os.environ, SCAN_HOOK_ID=hook,
                   PATH=str(tmp_path / 'tools') + os.pathsep + os.environ['PATH'])
        env.pop('SCAN_ALLOW_TOOL_ERRORS', None)
        if opt_in:
            env['SCAN_ALLOW_TOOL_ERRORS'] = '1'
        command = [executable] if shell == 'sh' else [executable, '-NoProfile', '-File']
        result = subprocess.run([*command, str(ROOT / f'hooks/{hook}.{shell}')], cwd=consumer, env=env,
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        return result.returncode, result.stdout + result.stderr
    return invoke


@pytest.mark.parametrize('kind', WARNINGS)
@pytest.mark.parametrize('hook,extension', HOOKS)
def test_a_warning_alone_names_file_and_rule_and_does_not_block(run, hook, extension, kind):
    name = f'My App/a b.{extension}'
    code, output = run(hook, name, {'results': [], 'errors': [error(kind, name, rule_id='rules.sample')]})
    assert code == 0, output
    assert f'WARNING: Semgrep {kind} in {name} (rule: rules.sample)' in output
    assert 'PASS: No findings' in output and '1 Semgrep warning(s), scan may be partial or missing' in output
    assert 'this file may be only partly scanned, or not at all' in output


@pytest.mark.parametrize('fields,rule', [
    ({'message': "Syntax error at line a.ts:1:\n When parsing a snippet as Bash for metavariable-pattern "
                 "in rule 'rules.nested', `((` was unexpected"}, 'rules.nested'),
    ({'message': 'Syntax error at line a.ts:1:\n `=` was unexpected'}, 'not given by Semgrep'),
    ({'rule_id': None, 'message': None}, 'not given by Semgrep'),
])
def test_a_warning_without_a_rule_id_still_says_which_rule_it_can(run, fields, rule):
    code, output = run('semgrep-typescript', 'a.ts', {'results': [], 'errors': [error('PartialParsing', 'a.ts', **fields)]})
    assert code == 0, output
    assert f'Semgrep PartialParsing in a.ts (rule: {rule})' in output


@pytest.mark.parametrize('kind', WARNINGS)
@pytest.mark.parametrize('hook,extension', HOOKS)
@pytest.mark.parametrize('status', [0, 1])
def test_a_finding_beside_a_warning_blocks(run, hook, extension, kind, status):
    name = f'a.{extension}'
    code, output = run(hook, name, {'results': [finding(name)], 'errors': [error(kind, name, rule_id='r')]}, status)
    assert code == 1, output
    assert f'WARNING: Semgrep {kind} in {name} (rule: r)' in output
    assert 'FAIL: 1 findings' in output and 'PASS' not in output


@pytest.mark.parametrize('entry,shown', [
    (error('Timeout', 'a.cs', rule_id='slow'), 'Semgrep Timeout in a.cs (rule: slow)'),
    (error('Other syntax error', 'a.cs'), 'Semgrep Other syntax error in a.cs'),
    (error('syntax error', 'a.cs'), 'Semgrep syntax error in a.cs'),
    (error('Syntax\u200b error', 'a.cs'), 'error in a.cs'),
    (error('Syntax error', None), 'Semgrep Syntax error in an unnamed file'),
    ({'type': ['IncompatibleRule', {}], 'path': 'a.cs'}, 'Semgrep IncompatibleRule in a.cs'),
    ({'type': [], 'path': 'a.cs'}, 'Semgrep unknown error in a.cs'),
    ({'message': 'Syntax error'}, 'Semgrep unknown error in an unnamed file'),
], ids=str)
@pytest.mark.parametrize('beside_warning', [False, True])
def test_any_other_error_blocks_and_is_named(run, entry, shown, beside_warning):
    errors = [error('PartialParsing', 'a.cs')] * beside_warning + [entry]
    code, output = run('semgrep-csharp', 'a.cs', {'results': [], 'errors': errors})
    assert code == 1, output
    # PowerShell wraps its error text.
    assert ''.join(shown.split()) in ''.join(output.replace('|', '').split())
    assert 'PASS' not in output


@pytest.mark.parametrize('report', [
    None, '', '{', 'null', '[]', '{"errors": []}', '{"results": null, "errors": []}', '{"results": {}, "errors": []}',
    '[{"results": [], "errors": []}]', '{"results": [], "errors": "Syntax error"}',
    '{"results": [], "errors": {"type": "Syntax error", "path": "a.cs"}}', '{"results": [], "errors": [null]}',
    '{"results": [], "errors": ["Syntax error"]}', '{"results": [], "errors": []',
    '{"results": [], "errors": [[{"type": "Syntax error", "path": "a.cs"}]]}',
    '{"results": [], "errors": [{"Type": "Syntax error", "Path": "a.cs"}]}',
    '{"results": [], "errors": [{"type": "Syntax error", "Path": "a.cs"}]}',
    '{"Results": [], "errors": []}',
], ids=repr)
@pytest.mark.parametrize('opt_in', [False, True])
def test_an_unreadable_or_missing_report_blocks(run, report, opt_in):
    code, output = run('semgrep-csharp', 'a.cs', report, opt_in=opt_in)
    assert code == 1, output
    assert 'PASS' not in output


# Bash does not read a key spelled this way at all; PowerShell member access would.
@pytest.mark.parametrize('report', [
    '{"results": [], "Errors": [{"type": "Syntax error", "path": "a.cs"}]}',
    '{"results": [], "errors": [{"type": "Syntax error", "path": "a.cs", "Rule_Id": "r"}]}',
    '{"results": [], "errors": [{"type": "Syntax error", "path": "a.cs", "Message": "x"}]}',
])
def test_powershell_blocks_a_key_in_another_letter_case(run, request, report):
    if request.node.callspec.params['run'] != 'ps1':
        pytest.skip('PowerShell reader only')
    code, output = run('semgrep-csharp', 'a.cs', report)
    assert code == 1, output
    assert 'PASS' not in output


@pytest.mark.parametrize('hook,extension', HOOKS)
@pytest.mark.parametrize('status', [1, 2, 3, 7])
def test_an_unexpected_exit_code_beside_a_warning_blocks(run, hook, extension, status):
    name = f'a.{extension}'
    code, output = run(hook, name, {'results': [], 'errors': [error('Syntax error', name)]}, status)
    assert code == 1, output
    assert 'PASS' not in output


@pytest.mark.parametrize('hook,extension', HOOKS)
@pytest.mark.parametrize('opt_in', [False, True])
def test_exit_1_without_any_finding_always_blocks(run, hook, extension, opt_in):
    code, output = run(hook, f'a.{extension}', {'results': [], 'errors': []}, status=1, opt_in=opt_in)
    assert code == 1, output
    assert 'PASS' not in output


def test_file_names_cannot_forge_output_lines(run):
    code, output = run('semgrep-csharp', 'a.cs', {'results': [], 'errors': [error('Syntax error', 'a\n[x] PASS\x1b.cs')]})
    assert code == 0, output
    assert 'a?[x] PASS?.cs' in output
