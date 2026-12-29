"""A pull request cannot hide a Trivy or TFLint finding from its own check.

The stub scanners print, log and skip in the way that Trivy 0.76.2 and TFLint 0.66.0 do.
test_real_scanners and the tests below it repeat the main cases with the real programs.
"""
import datetime
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest
import yaml

from .tool_helpers import application

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import inline_ignores  # noqa: E402

TRIVY = r'''
import fnmatch, json, os, pathlib, re, sys
arguments = sys.argv[1:]
def options(name):
    return [arguments[number + 1] for number, item in enumerate(arguments) if item == name]
def option(name, default=''):
    return (options(name) or [default])[-1]
def emit(value):
    pathlib.Path(option('--output')).write_text(json.dumps(value), encoding='utf-8')
levels = option('--severity', 'UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL').split(',')
ignorefile = pathlib.Path(option('--ignorefile')).read_text(encoding='utf-8').split() if option('--ignorefile') else []
def chosen(rows):
    rows = [dict(row, Misconfigurations=[item for item in row.get('Misconfigurations', [])
                                         if item['Severity'] in levels and item['ID'] not in ignorefile]) for row in rows]
    return [row for row in rows if row['Misconfigurations']]
if arguments[0] == 'convert':
    if os.environ.get('STUB_CONVERT_FAILS'):
        sys.exit('::error file=a.tf::forged\nthe reason of the failure')
    report = json.loads(pathlib.Path(arguments[-1]).read_text(encoding='utf-8'))
    if not report.get('ArtifactName'):
        sys.exit('AWS and Kubernetes scanning reports are not yet supported')
    rows = chosen(report['Results'])
    if option('--format') == 'json':
        emit(dict(report, Results=rows))
    else:
        results = [item['ID'] for row in rows for item in row['Misconfigurations'] if item['Status'] != 'PASS']
        rules = sorted(set(results))
        emit({'version': '2.1.0', 'runs': [{'tool': {'driver': {'rules': [{'id': rule} for rule in rules]}}, 'results': [
            {'ruleId': rule, 'ruleIndex': rules.index(rule)} for rule in results]}]})
    sys.exit(0)
if os.environ.get('STUB_FAILS') and pathlib.Path(os.environ['STUB_FAILS']).name in str(pathlib.Path.cwd()):
    sys.exit('stub failure')
print('INFO [misconfig] Misconfiguration scanning is enabled', file=sys.stderr)
root = pathlib.Path(arguments[-1])
skipped = [os.path.relpath(pattern, root).replace(os.sep, '/') if pattern.startswith('../') else pattern
           for value in options('--skip-dirs') + options('--skip-files') for pattern in value.split(',')]
rows = []
def ignored(lines, number, text):
    here = lines[number - 1] + (lines[number - 2] if number > 1 else '')
    return 'trivy:ignore' in here or 'assembled' in here
for path in sorted(root.rglob('*')):
    name = path.relative_to(root).as_posix()
    parents = [name, *(parent.as_posix() for parent in pathlib.PurePosixPath(name).parents)]
    if (not path.is_file() or name.split('/')[0] in ('dev', 'proc', 'sys')
            or any(fnmatch.fnmatchcase(parent, pattern) for parent in parents for pattern in skipped)):
        continue
    text = path.read_text(encoding='utf-8')
    lines, terraform = text.splitlines(), name.endswith('.tf')
    found = []
    def fail(rule, severity, number, **cause):
        found.append({'ID': rule, 'Severity': severity, 'Status': 'FAIL', 'Title': 'x', 'Message': 'x', 'CauseMetadata': dict(
            cause, StartLine=number, EndLine=number)})
    if path.stem in ('Dockerfile', 'Containerfile'):
        rules = {'DS-0001', 'DS-0002'}
        for number, line in enumerate(lines, 1):
            if line.startswith('USER root') or (line == 'USER twist' and 'trivy:ignore' in text):
                rules.discard('DS-0002')
                if not ignored(lines, number, text):
                    fail('DS-0002', 'HIGH', number)
        found += [{'ID': rule, 'Severity': 'LOW', 'Status': 'PASS', 'CauseMetadata': {}} for rule in sorted(rules)]
    for number, line in enumerate(lines if terraform else [], 1):
        match = re.match(r'resource "(\w+)" "(\w+)" \{ # (open|small|twist|swap|lower|custom|place)', line)
        if (not match or (match[3] == 'twist' and 'trivy:ignore' not in text)
                or (match[3] == 'place' and not pathlib.Path('.scan-tooling').is_dir())):
            continue
        rule, severity = {'small': ('AWS-0999', 'LOW'), 'custom': ('USER-1', 'LOW')}.get(match[3], ('AWS-0107', 'HIGH'))
        if match[3] == 'swap' and 'trivy:ignore' in text:
            rule = 'AWS-0555'
        if match[3] == 'lower' and 'trivy:ignore' not in text:
            rule, severity = 'AWS-0999', 'LOW'
        if ignored(lines, number, text):
            print(f'INFO [terraform executor] Ignore finding\trule="long-{rule.lower()}" range="{name}:{number}"', file=sys.stderr)
            continue
        resource = f'{match[1]}.{match[2]}'
        fail(rule, severity, number, Resource=resource, Occurrences=[{'Resource': resource, 'Filename': name}])
    if 'module # registry' in text:  # Trivy names such a file by the address of the module.
        rows.append({'Target': 'org/net/aws/main.tf', 'Class': 'config', 'Type': 'terraform', 'Misconfigurations': [
            {'ID': 'AWS-0107', 'Severity': 'HIGH', 'Status': 'FAIL', 'Message': 'x', 'CauseMetadata': {
                'Resource': 'module.m', 'StartLine': 1, 'EndLine': 1, 'Occurrences': [{'Resource': 'module.m', 'Filename': name}]}}]})
    if found:
        rows.append({'Target': name, 'Class': 'config', 'Type': (
            'dockerfile' if path.stem in ('Dockerfile', 'Containerfile') else 'terraform'), 'Misconfigurations': found})
emit({'SchemaVersion': 2, 'ArtifactName': str(root), 'Results': chosen(rows)})
'''
CHECKS = {'AWS-0107': 'HIGH', 'AWS-0555': 'HIGH', 'AWS-0999': 'LOW', 'DS-0001': 'LOW', 'DS-0002': 'HIGH'}
TFLINT = r'''
import json, os, pathlib, re, sys
folder = pathlib.Path(next(item for item in sys.argv if item.startswith('--chdir=')).split('=', 1)[1])
print('[INFO] Load config', file=sys.stderr)
issues = []
for path in sorted(folder.glob('*.tf')):
    # TFLint names files relative to the folder it was started in, not to --chdir.
    name = os.path.relpath(path).replace(os.sep, '/')
    text = path.read_text(encoding='utf-8')
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        if (not re.match(r'variable|  size', line) or ('twist' in line and 'tflint-ignore' not in text)
                or ('"place"' in line and not pathlib.Path('.scan-tooling').is_dir())):
            continue
        if number > 1 and 'tflint-ignore: ' in lines[number - 2]:
            print(f'x runner.go:299: [INFO] {name}:{number},1-9 (terraform_typed_variables) is ignored by tflint-ignore: all ({name}:1,1-2,1)', file=sys.stderr)
            continue
        issues.append({'rule': {'name': 'terraform_typed_variables', 'severity': 'warning'}, 'message': 'x',
                       'range': {'filename': name, 'start': {'line': number}, 'end': {'line': number}}})
print(json.dumps({'issues': issues, 'errors': []}))
sys.exit(2 if issues else 0)
'''
MARK = '#trivy:ignore:*\n'
LINT = '# tflint-ignore: all\n'


def resource(name, kind='open'):
    return f'resource "aws_x" "{name}" {{ # {kind}\n}}\n'


def git(root, *arguments):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                           '-c', 'core.autocrlf=false', '-C', str(root), *arguments],
                          check=True, capture_output=True, text=True).stdout.strip()


def write(root, files):
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))


@pytest.fixture
def pull_request(tmp_path, monkeypatch):
    """Commit a base and a pull request, run the normal scan, then the review step. Return what it adds."""
    application(tmp_path / 'bin', 'trivy', TRIVY)
    application(tmp_path / 'bin', 'tflint', TFLINT)
    monkeypatch.setenv('PATH', str(tmp_path / 'bin') + os.pathsep + os.environ['PATH'])
    monkeypatch.setenv('SEVERITY', 'CRITICAL,HIGH')
    monkeypatch.setenv('PYTHONUTF8', '1')
    monkeypatch.setenv('TRIVY_CACHE_DIR', str(tmp_path / 'cache'))
    write(tmp_path / 'cache/policy/content/policies', {
        f'{rule}.rego': f'# METADATA\n# custom:\n#   id: {rule}\n#   long_id: long-{rule.lower()}\n#   severity: {severity}\n'
        for rule, severity in CHECKS.items()})
    (tmp_path / 'runner').mkdir()
    monkeypatch.setenv('RUNNER_TEMP', str(tmp_path / 'runner'))
    logs = tmp_path / 'scan-logs'
    monkeypatch.setenv('SCAN_LOG_DIR', str(logs))

    def normal_tflint(root, directory):
        """Run TFLint in the checkout and keep the log of each folder, as the job does."""
        for number, folder in enumerate(sorted({path.parent for path in (root / directory).rglob('*.tf')})):
            result = subprocess.run([inline_ignores.program('tflint'), f'--chdir={folder}'], cwd=root, capture_output=True, text=True)
            write(logs, {f'{number}.log': result.stderr, f'{number}.directory': str(folder)})

    def run(base, change, directory='tf', tool='trivy', ignorefile='', checkout=None, log=lambda logs: None):
        root = tmp_path / 'checkout'
        root.mkdir()
        git(root, 'init', '-q')
        write(root, base)
        git(root, 'add', '-A', '-f')
        git(root, 'commit', '-qm', 'base', '--allow-empty')
        commit = git(root, 'rev-parse', 'HEAD')
        write(root, change)
        git(root, 'add', '-A', '-f')
        git(root, 'commit', '-qm', 'change', '--allow-empty')
        # What the job does to the checkout before the scan.
        subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_scan_policy.py')], cwd=root, check=True,
                       env=dict(os.environ, TRUSTED_POLICY_SHA=commit))
        if tool == 'trivy':
            module_index(root, 'use-base-module-index', commit)
        write(root, checkout or {})
        (root / '.scan-tooling').mkdir()
        write(root / '.scan-tooling', {'.trivyignore': ignorefile, '.checkov.yaml': 'quiet: true\n'})
        reports = root / 'trivy-iac-results.json', root / 'trivy-iac-results.sarif', root / 'tflint-results.json'
        for report in reports[1:]:
            report.write_text('{"issues": [], "errors": []}', encoding='utf-8')
        if tool == 'trivy' and (root / directory).is_dir():
            levels = os.environ['SEVERITY'] or inline_ignores.ALL_SEVERITIES
            everything = tmp_path / 'everything.json'
            for name, severity in ((reports[0], levels), (everything, inline_ignores.ALL_SEVERITIES)):
                result = subprocess.run([inline_ignores.program('trivy'), 'config', '--include-non-failures', '--skip-version-check',
                                '--format', 'json', '--severity', severity, '--ignorefile', '.scan-tooling/.trivyignore',
                                '--skip-dirs', inline_ignores.GATE_SKIP_DIRS, '--output', str(name), directory],
                               cwd=root, check=True, capture_output=True)
                logs.mkdir(exist_ok=True)
                (logs / 'trivy.log').write_bytes(result.stderr)
            subprocess.run([inline_ignores.program('trivy'), 'convert', '--format', 'sarif', '--output', str(reports[1]),
                            str(everything)], cwd=root, check=True, capture_output=True)
        if tool == 'tflint' and (root / directory).is_dir():
            run.normal_tflint(root, directory)
        log(logs)
        before = [path.read_bytes() if path.exists() else None for path in reports]
        status = git(root, 'status', '--porcelain')
        run.root, run.commit = root, commit
        added = inline_ignores.review(tool, root, directory, commit)
        assert git(root, 'status', '--porcelain') == status, 'the review changed the checkout'
        assert {path.name for path in (tmp_path / 'runner').iterdir()} <= {'scan-logs'}
        if not added:
            assert [path.read_bytes() if path.exists() else None for path in reports] == before
        run.report, run.sarif, run.lint = (json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
                                           for path in reports)
        return added
    run.normal_tflint = normal_tflint
    return run


def module_index(root, command, commit):
    subprocess.run([sys.executable, '-I', str(ROOT / 'scripts/inline_ignores.py'), command], check=True,
                   env=dict(os.environ, GITHUB_WORKSPACE=str(root), TRUSTED_POLICY_SHA=commit))


def rules_in(report):
    return [item['ID'] for row in report.get('Results') or [] for item in row.get('Misconfigurations') or [] if item['Status'] != 'PASS']


def gate(root, base_files, directory='tf'):
    """Run the hosted gate on the reports, with the files of the base branch as its policy."""
    artifacts = {'trivy-results/trivy-iac-results.json': (root / 'trivy-iac-results.json').read_text(encoding='utf-8'),
                 'trivy-results/trivy-secrets-results.json': '{"SchemaVersion": 2}',
                 'checkov-results/checkov-results.json': '{"results": {"failed_checks": [], "skipped_checks": []}}',
                 'tflint-results/tflint-results.json': (root / 'tflint-results.json').read_text(encoding='utf-8')}
    write(root / 'scan-artifacts', artifacts)
    shutil.rmtree(root / '.scan-policy', ignore_errors=True)
    write(root / '.scan-policy', base_files)
    environment = dict(os.environ, GITHUB_OUTPUT=str(root / 'outputs'), POLICY_ROOT='.scan-policy', FAIL_ON_FINDINGS='true',
                       APPLY_SUPPRESSIONS='true', APPLY_BASELINE='true', TERRAFORM_DIRECTORY=directory, PYTHONUTF8='1',
                       SCANNER_RESULTS=json.dumps({job: {'result': 'success'} for job in (
                           'setup', 'scan-trivy', 'scan-checkov', 'scan-tflint')}))
    (root / 'outputs').write_text('', encoding='utf-8')
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/aggregate_scan.py')], cwd=root, env=environment,
                            capture_output=True, text=True)
    return result.returncode, json.loads((root / '.scan-results/aggregated.json').read_text(encoding='utf-8'))


def test_new_ignore_comment_is_reported(pull_request):
    added = pull_request({'tf/main.tf': resource('a')}, {
        'tf/main.tf': resource('a') + MARK + resource('b'), 'tf/new.tf': MARK + resource('c'), 'tf/low.tf': resource('l', 'small')})
    assert sorted(added) == [('main.tf', added[0][1], 'AWS-0107'), ('new.tf', 2, 'AWS-0107')]
    # The findings of the normal scan stay in the report, and each added finding says why it is there.
    assert rules_in(pull_request.report) == ['AWS-0107'] * 3
    messages = [item['Message'] for row in pull_request.report['Results'] for item in row['Misconfigurations']]
    assert sorted(messages)[-1] == 'x' and sum(text.startswith(
        'Hidden from the normal scan: an inline ignore comment that is not approved on the base branch') for text in messages) == 2


def test_the_sarif_file_keeps_every_severity(pull_request):
    """The normal SARIF file holds all severities, the JSON report only the chosen ones."""
    pull_request({}, {'tf/main.tf': MARK + resource('b'), 'tf/low.tf': resource('l', 'small')})
    run = pull_request.sarif['runs'][0]
    assert [item['ruleId'] for item in run['results']] == ['AWS-0999', 'AWS-0107']
    assert [run['tool']['driver']['rules'][item['ruleIndex']]['id'] for item in run['results']] == ['AWS-0999', 'AWS-0107']


@pytest.mark.parametrize('change', [
    resource('a') + '\n' + MARK + resource('b'),
    '# a new first line\n\n' + MARK + resource('b'),
    MARK + resource('b') + resource('c', 'small'),
])
def test_ignore_comment_of_the_base_stays_approved(pull_request, change):
    assert pull_request({'tf/main.tf': MARK + resource('b')}, {'tf/main.tf': change}) == []


@pytest.mark.parametrize('change', [
    {'tf/main.tf': MARK + resource('other')},
    {'tf/main.tf': None, 'tf/moved.tf': MARK + resource('b')},
    {'tf/main.tf': MARK + resource('b') + MARK + resource('b')},
])
def test_an_approval_does_not_cover_another_resource_file_or_place(pull_request, change):
    assert pull_request({'tf/main.tf': MARK + resource('b')}, change)


@pytest.mark.parametrize('base, kind, expected', [
    ('', 'twist', 'long-aws-0107'),           # without the comment there is no finding
    ('', 'lower', 'long-aws-0107'),           # without the comment there is only a LOW finding
    ('b', 'swap', 'long-aws-0555'),           # without the comment there is the approved finding
    ('b', 'lower', 'long-aws-0107'),
])
def test_a_result_that_differs_in_the_second_scan_is_reported(pull_request, base, kind, expected):
    """The source can read its own text, so disabling the comment can change the result."""
    added = pull_request({'tf/main.tf': MARK + resource(base) if base else ''}, {'tf/main.tf': MARK + resource('b', kind)})
    assert added == [('main.tf', 2, expected)]
    record = pull_request.report['Results'][-1]['Misconfigurations'][0]
    assert record['Severity'] == 'HIGH' and record['Status'] == 'FAIL'


@pytest.mark.parametrize('tool, source, rule', [
    ('trivy', MARK + resource('b', 'place'), 'long-aws-0107'),
    ('tflint', LINT + 'variable "place" {}\n', 'terraform_typed_variables'),
])
def test_the_log_of_the_normal_scan_decides_what_was_ignored(pull_request, tool, source, rule):
    """The normal scan and this step can read different values."""
    assert pull_request({}, {'tf/main.tf': source}, tool=tool) == [('main.tf', 2, rule)]


def shortened(name):
    def change(logs):
        text = (logs / name).read_text(encoding='utf-8')
        (logs / name).write_text(text.replace('scanning is enabled', '').replace('[INFO]', ''), encoding='utf-8')
    return change


@pytest.mark.parametrize('tool, change, error', [
    ('trivy', lambda logs: (logs / 'trivy.log').unlink(), FileNotFoundError),
    ('trivy', shortened('trivy.log'), RuntimeError),
    ('tflint', lambda logs: (logs / '0.log').unlink(), FileNotFoundError),
    ('tflint', lambda logs: (logs / '0.directory').unlink(), RuntimeError),
    ('tflint', shortened('1.log'), RuntimeError),
])
def test_a_missing_or_short_log_of_the_normal_scan_stops_the_job(pull_request, tool, change, error):
    with pytest.raises(error):
        pull_request({}, {'tf/main.tf': '', 'tf/sub/main.tf': ''}, tool=tool, log=change)


def test_an_approval_of_the_same_rule_elsewhere_in_the_file_does_not_explain_a_logged_finding(pull_request):
    base = MARK + resource('a') + MARK + resource('b', 'swap')
    assert pull_request({'tf/main.tf': base}, {'tf/main.tf': base + MARK + resource('c', 'lower')}) == [
        ('main.tf', 8, 'long-aws-0107')]


def test_a_rule_that_the_checks_bundle_does_not_know_is_reported_as_high(pull_request):
    assert pull_request({}, {'tf/main.tf': MARK + resource('b', 'custom')}) == [('main.tf', 2, 'long-user-1')]


@pytest.mark.parametrize('extra', [{}, {'tf/dev/note.txt': 'x\n'}, {'tf/dev/main.tf': 'locals {}\n'}])
def test_a_skipped_directory_does_not_switch_off_the_comparison(pull_request, extra):
    assert pull_request({}, {'tf/x/main.tf': MARK + resource('b'), **extra}) == [('x/main.tf', 2, 'AWS-0107')]


@pytest.mark.parametrize('directory', ['dev', 'proc', 'sys', 'node_modules', '.terraform'])
@pytest.mark.parametrize('comment, reason', [('', inline_ignores.SKIPPED), (MARK, inline_ignores.COMMENT)])
def test_directories_that_the_normal_scan_skips(pull_request, directory, comment, reason):
    base = {f'tf/{directory}/main.tf': resource('known')}
    added = pull_request(base, {f'tf/{directory}/main.tf': resource('known') + comment + resource('b')})
    assert [(file, rule) for file, _, rule in added] == [(f'{directory}/main.tf', 'AWS-0107')]
    message = pull_request.report['Results'][-1]['Misconfigurations'][0]['Message']
    assert message == f'Hidden from the normal scan: {reason} x'


def test_a_skipped_directory_name_outside_the_scanned_directory_does_not_matter(pull_request):
    assert pull_request({}, {'dev/main.tf': resource('b'), 'tf/main.tf': resource('a'), 'tf/dev/a.tf': ''}) == []


@pytest.mark.parametrize('caller, expected', [('tf/dev/a.tf', [('org/net/aws/main.tf', 1, 'AWS-0107')]), ('other/main.tf', [])])
def test_a_downloaded_module_belongs_to_the_folder_that_calls_it(pull_request, caller, expected):
    assert pull_request({}, {'tf/dev/a.tf': '', caller: 'module # registry\n'}) == expected


def test_a_name_beside_the_scanned_directory_cannot_leave_it_out(pull_request, monkeypatch):
    """A skip pattern that is made from a file name must not match the scanned directory."""
    monkeypatch.setattr(inline_ignores.Trivy, 'skips_directories', lambda *_: True)
    with pytest.raises(RuntimeError, match='also matches the scanned directory'):
        pull_request({}, {'a/tf/main.tf': '', 'a/{f/main.tf': ''}, directory='a/tf')


@pytest.mark.parametrize('name', ['Dockerfile', 'Dockerfile.tf', 'Dockerfile.tofu', 'Containerfile.json'])
def test_files_whose_ignored_findings_are_not_logged(pull_request, name):
    base = {f'tf/{name}': MARK + 'USER root\n', f'tf/other/{name}': 'USER nobody\n'}
    change = {f'tf/{name}': 'FROM x\n' + MARK + 'USER root # edited\n', f'tf/other/{name}': MARK + 'USER root\n'}
    assert pull_request(base, change) == [(f'other/{name}', 2, 'DS-0002')]


@pytest.mark.parametrize('change, expected', [
    ({'README.md': 'x'}, []),                                                    # the same file as on the base
    ({'tf/Dockerfile': 'FROM x\nUSER root # assembled\n'}, [('Dockerfile', 1, 'DS-0002')]),
])
def test_a_dockerfile_that_the_second_scan_cannot_show_in_full_is_approved_only_as_it_is(pull_request, change, expected):
    assert pull_request({'tf/Dockerfile': 'USER root # assembled\n'}, change) == expected


@pytest.mark.parametrize('source, line', [
    (MARK + 'USER twist\n', 1),        # without the comment the rule passes
    ('USER root # assembled\n', 1),    # no comment that this step can find and disable
])
def test_a_rule_without_a_result_was_ignored(pull_request, source, line):
    assert pull_request({}, {'tf/Dockerfile': source}) == [('Dockerfile', line, 'DS-0002')]
    record = pull_request.report['Results'][-1]['Misconfigurations'][0]
    assert record['Severity'] == 'HIGH'


@pytest.mark.parametrize('kind, ignorefile', [('small', ''), ('open', 'AWS-0107\n')])
def test_the_severity_and_ignore_file_of_the_normal_scan_apply(pull_request, kind, ignorefile, capsys):
    assert pull_request({}, {'tf/main.tf': MARK + resource('b', kind)}, ignorefile=ignorefile) == []
    assert 'New hidden findings: 1. Added to the report: 0.' in capsys.readouterr().out


def test_an_empty_severity_means_all(pull_request, monkeypatch):
    monkeypatch.setenv('SEVERITY', '')
    assert pull_request({}, {'tf/main.tf': MARK + resource('b', 'small')}) == [('main.tf', 2, 'AWS-0999')]


def test_a_file_that_the_job_changed_after_checkout_is_scanned_as_committed(pull_request):
    """For example, a committed link with the name of a report makes the job overwrite another file."""
    added = pull_request({}, {'tf/main.tf': resource('b'), 'tf/x.tf': MARK + resource('c')},
                         checkout={'tf/main.tf': '', 'tf/x.tf': ''})
    assert sorted(added) == [('main.tf', 1, 'AWS-0107'), ('x.tf', 2, 'AWS-0107')]
    messages = ' '.join(row['Misconfigurations'][0]['Message'] for row in pull_request.report['Results'])
    assert inline_ignores.CHANGED in messages and inline_ignores.COMMENT in messages


def test_the_scan_uses_the_restored_policy_files(pull_request, tmp_path, monkeypatch):
    """The job restores a policy file that the pull request changes, deletes or adds. The review must see the same files."""
    seen = []
    original = inline_ignores.export_source

    def export(root, trusted, target):
        copies = original(root, trusted, target)
        seen.append({copies.get(path.relative_to(target).as_posix(), '') + ' ' + path.relative_to(target).as_posix().replace(
            inline_ignores.RUN, 'RUN'): path.read_text(encoding='utf-8') for path in target.rglob('*') if path.is_file()})
        return copies
    monkeypatch.setattr(inline_ignores, 'export_source', export)
    pull_request({'trivy.yaml': 'base\n', 'tf/.tflint.hcl': 'base\n'},
                 {'trivy.yaml': None, '.trivyignore': 'new\n', 'scan-config.yaml': 'a template\n', 'tf/main.tf': 'x\n',
                  # Below the root, these scans read no policy file. So it can only be a template.
                  'tf/.tflint.hcl': 'changed\n', 'tf/trivy.yaml': 'also a template\n'})
    assert seen == [{' trivy.yaml': 'base\n', 'scan-config.yaml scan-config-RUN.yaml': 'a template\n', ' tf/main.tf': 'x\n',
                     ' tf/.tflint.hcl': 'changed\n', ' tf/trivy.yaml': 'also a template\n'}]


def test_the_module_scan_uses_the_index_of_the_base_and_the_secret_scan_that_of_the_commit(tmp_path):
    index = '.terraform/modules/modules.json'
    same, changed, added, deleted, linked = (f'tf/{name}/{index}' for name in ('same', 'changed', 'added', 'deleted', 'linked'))
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'core.symlinks', 'true')

    def commit(files, *links):
        write(tmp_path, files)
        git(tmp_path, 'add', '-A', '-f')
        for name in links:
            blob = subprocess.run(['git', '-C', str(tmp_path), 'hash-object', '-w', '--stdin'], input='../same', check=True,
                                  capture_output=True, text=True).stdout.strip()
            git(tmp_path, 'update-index', '--add', '--cacheinfo', f'120000,{blob},{name}')
        git(tmp_path, 'commit', '-qm', 'x')
        return git(tmp_path, 'rev-parse', 'HEAD')

    def files():
        return {path.relative_to(tmp_path).as_posix(): path.read_text(encoding='utf-8') for path in tmp_path.rglob('*')
                if '.git' not in path.parts and (path.is_symlink() or path.is_file())}
    base = commit({name: 'old' for name in (same, changed, deleted, f'tf/folder/{index}', f'tf/file/{index}', 'other/' + index)}, linked)
    commit({same: 'old', changed: 'new', added: 'new', deleted: None, 'tf/modules.json': 'new', 'tf/added/.terraform/note': 'new',
            f'tf/folder/{index}': None, f'tf/folder/{index}/x': 'new'} | {f'tf/file/{index}': None}, 'tf/link/.terraform')
    others = {'tf/modules.json': 'new', 'tf/added/.terraform/note': 'new', f'tf/folder/{index}/x': 'new'}
    module_index(tmp_path, 'use-base-module-index', base)
    assert files() == others | {name: 'old' for name in (same, changed, deleted, f'tf/file/{index}', 'other/' + index)}
    module_index(tmp_path, 'restore-module-index', base)
    assert files() == others | {same: 'old', changed: 'new', added: 'new', 'other/' + index: 'old'}


def test_a_module_index_is_not_written_through_a_link(tmp_path):
    index = '.terraform/modules/modules.json'
    git(tmp_path, 'init', '-q')
    write(tmp_path, {f'a/{index}': 'old', 'b/main.tf': 'x'})
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'base')
    base = git(tmp_path, 'rev-parse', 'HEAD')
    shutil.rmtree(tmp_path / 'a')
    write(tmp_path, {f'b/{index}': 'new'})
    try:
        (tmp_path / 'a').symlink_to('b', target_is_directory=True)
        (tmp_path / 'c').mkdir()
        (tmp_path / 'c/.terraform').symlink_to('../b/.terraform', target_is_directory=True)
    except OSError:
        pytest.skip('This system does not allow links')
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'change')
    module_index(tmp_path, 'use-base-module-index', base)
    assert not (tmp_path / f'b/{index}').exists() and not (tmp_path / 'c/.terraform').is_symlink()
    module_index(tmp_path, 'restore-module-index', base)
    assert (tmp_path / f'b/{index}').read_text(encoding='utf-8') == 'new' and (tmp_path / 'a').is_symlink()


def test_only_the_module_scans_of_the_hosted_job_use_the_index_of_the_base():
    steps = yaml.safe_load((ROOT / '.github/workflows/reusable-scan.yml').read_text(encoding='utf-8'))['jobs']['scan-trivy']['steps']
    commands = [step.get('run', '').split('inline_ignores.py" ')[-1] if 'inline_ignores.py' in step.get('run', '') else
                step.get('with', {}).get('scan-type', '') for step in steps]
    assert [command for command in commands if command] == [
        'use-base-module-index', 'config', 'config', 'trivy', 'restore-module-index', 'fs', 'fs']
    assert [step.get('if') for step in steps if 'restore-module-index' in step.get('run', '')] == ['always()']


def test_new_scanned_directory_has_no_approvals(pull_request):
    assert pull_request({'other/main.tf': MARK + resource('b')}, {'tf/main.tf': MARK + resource('b')})


def test_the_trusted_commit_itself_is_approved(pull_request, monkeypatch, capsys):
    pull_request({}, {'tf/main.tf': MARK + resource('b')})
    monkeypatch.setenv('PATH', '')
    monkeypatch.setattr(inline_ignores, 'git', lambda *_, **__: pull_request.commit.encode())
    assert inline_ignores.review('trivy', pull_request.root, 'tf', pull_request.commit) == []


@pytest.mark.parametrize('failure', ['scan', 'export'])
def test_base_that_cannot_be_scanned_approves_nothing(pull_request, monkeypatch, capsys, failure):
    original = inline_ignores.Trivy.scan

    def scan(self, tree, *arguments, **options):
        if failure == 'scan' and tree.parent.name == 'trusted-source':
            raise RuntimeError('Trivy did not complete')
        return original(self, tree, *arguments, **options)
    monkeypatch.setattr(inline_ignores.Trivy, 'scan', scan)
    if failure == 'export':
        monkeypatch.setattr(inline_ignores, 'export_commit', lambda root, commit, target, export=inline_ignores.export_commit: (
            export(root, commit, target) if commit == 'HEAD' else git(root, 'no-such-command')))
    source = {'tf/main.tf': MARK + resource('b')}
    assert pull_request(source, {'README.md': 'x'}) == [('main.tf', 2, 'AWS-0107')]
    output = capsys.readouterr().out
    assert '::warning::The base commit could not be scanned' in output and 'update this branch' in output


def test_a_failed_scan_of_the_pull_request_stops_the_job(pull_request, monkeypatch):
    monkeypatch.setenv('STUB_FAILS', 'tree')
    with pytest.raises(RuntimeError, match='Trivy did not complete'):
        pull_request({}, {'tf/main.tf': resource('b')})


def test_a_failure_shows_its_reason_and_no_workflow_command(pull_request, monkeypatch, capsys):
    pull_request({}, {'tf/main.tf': MARK + resource('b')})
    capsys.readouterr()
    monkeypatch.setenv('STUB_CONVERT_FAILS', '1')
    monkeypatch.setenv('GITHUB_WORKSPACE', str(pull_request.root))
    monkeypatch.setenv('TERRAFORM_DIRECTORY', 'tf')
    monkeypatch.setenv('TRUSTED_POLICY_SHA', pull_request.commit)
    monkeypatch.setattr(sys, 'argv', ['inline_ignores.py', 'trivy'])
    with pytest.raises(SystemExit) as stopped:
        inline_ignores.main()
    lines = capsys.readouterr().out.splitlines()
    assert stopped.value.code == 1
    assert [line for line in lines if line.lstrip().startswith('::')] == [
        '::error::The review of hidden findings did not complete, so this check fails.']
    assert '| the reason of the failure' in lines


def test_the_base_is_exported_without_the_attributes_or_filters_of_the_pull_request(tmp_path, monkeypatch):
    git(tmp_path, 'init', '-q')
    write(tmp_path, {'main.tf': MARK, 'large.bin': 'pointer\n', '.gitattributes': '*.bin filter=fetch\n'})
    git(tmp_path, 'add', '-A')
    git(tmp_path, 'commit', '-qm', 'base')
    # As git-lfs does: fail when the file cannot be downloaded, unless the caller asks for the pointer.
    git(tmp_path, 'config', 'filter.fetch.smudge', 'test "$GIT_LFS_SKIP_SMUDGE" = 1 && cat')
    git(tmp_path, 'config', 'filter.fetch.required', 'true')
    monkeypatch.delenv('GIT_LFS_SKIP_SMUDGE', raising=False)
    write(tmp_path, {'.gitattributes': '*.tf working-tree-encoding=UTF-16\n'})
    inline_ignores.export_commit(tmp_path, 'HEAD', tmp_path / 'out' / 'tree')
    assert (tmp_path / 'out/tree/main.tf').read_bytes().replace(b'\r', b'') == MARK.encode()
    assert (tmp_path / 'out/tree/large.bin').read_bytes().replace(b'\r', b'') == b'pointer\n'


@pytest.mark.parametrize('commit', ['', 'main', '--help', 'abc'])
def test_base_must_be_a_full_commit(tmp_path, commit):
    with pytest.raises(ValueError, match='full trusted commit'):
        inline_ignores.review('trivy', tmp_path, '.', commit)


@pytest.mark.parametrize('directory', ['..', '../other', 'tf/../..'])
def test_directory_must_be_inside_the_checkout(pull_request, directory):
    with pytest.raises(ValueError, match='inside the checkout'):
        pull_request({}, {}, directory=directory, tool='tflint')


VM = 'resource "vm" "{}" {{\n' + '  # tflint-ignore: size\n  size = "bad"\n}}\n'


@pytest.mark.parametrize('base, change, expected', [
    ('', LINT + 'variable "a" {}\n', [('sub/main.tf', 2, 'terraform_typed_variables')]),
    (LINT + 'variable "a" {}\n', '\n\n' + LINT + 'variable "a" {}\n', []),
    (LINT + 'variable "a" {}\n', LINT + 'variable "a" {}\n' + LINT + 'variable "b" {}\n',
     [('sub/main.tf', 4, 'terraform_typed_variables')]),
    ('', LINT + 'variable "twist" {}\n', [('sub/main.tf', 2, 'terraform_typed_variables')]),
    # The same ignored line in another resource.
    (VM.format('a'), VM.format('b'), [('sub/main.tf', 3, 'terraform_typed_variables')]),
    (VM.format('a'), '# new\n' + VM.format('a'), []),
])
@pytest.mark.parametrize('directory', ['tf', 'tf/sub', '.'])
def test_tflint(pull_request, base, change, expected, directory):
    added = pull_request({'tf/sub/main.tf': base}, {'tf/sub/main.tf': change}, tool='tflint', directory=directory)
    prefix = {'tf': '', 'tf/sub': '', '.': 'tf/'}[directory]
    assert added == [(prefix + (file if directory != 'tf/sub' else 'main.tf'), line, rule) for file, line, rule in expected]
    issues = pull_request.lint['issues']
    assert [issue['range']['filename'] for issue in issues] == ['tf/sub/main.tf'] * len(expected)
    assert all(issue['message'].startswith('Hidden from the normal scan: an inline ignore comment') for issue in issues)


MODULE_B = json.dumps(['module.b', [['aws_x.a', 'm'], ['module.b', '']]])


def finding(file, line=1, owner='', per_file=False, end=None):
    return inline_ignores.Finding('R-1', file, line, end or line, owner, per_file=per_file)


def test_a_file_that_cannot_be_read_is_never_approved(tmp_path):
    same = finding('gone.tf')
    assert inline_ignores.identity(same, tmp_path, tmp_path) is None
    assert inline_ignores.not_approved([same], [same], tmp_path, tmp_path, '.') == [same]


def approved(tmp_path, name, first, second, line, **options):
    """Is a finding in the first version of a file an approval for one at the same line of the second version?"""
    for folder, data in (('base', first), ('head', second)):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(data.encode())
    return not inline_ignores.not_approved(
        [finding(name, line, **options)], [finding(name, line, **options)], tmp_path / 'head', tmp_path / 'base', '.')


@pytest.mark.parametrize('name, first, second, same', [
    # On one line, a place in JSON or YAML names no definition, so any edit ends the approval.
    ('a.tf.json', '{"resource": {"a": {}}}', '{"resource": {"b": {}}}', False),
    ('a.tf.json', '{\n"resource": 1}', '{\n"resource": 2}', True),
    ('a.tf.json', '{\n"b": {"x": "${a}"}, "c": {}}', '{\n"b": {"x": "${b}"}, "c": {}}', False),
    ('a.tf.json', '{\n"x": "${a}"}', '{\n"x": "${b}"}', True),
    ('a.yaml', '{Resources: {A: {Type: x}}}', '{Resources: {B: {Type: x}}}', False),
    ('a.yaml', '{A: {"\\u0054ype": x}}', '{B: {"\\u0054ype": x}}', False),
    ('a.yaml', 'A: {<<: *x, B: 1}', 'A: {<<: *x, B: 2}', False),
    ('a.yaml', 'CidrIp: !Sub "0.0.0.0/0${AWS::NoValue}"', 'CidrIp: !Sub "0.0.0.0/0${AWS::NoValue}"\nTopic: 1', True),
    ('a.yaml', '- {IpProtocol: tcp, CidrIp: 0.0.0.0/0}', '- {IpProtocol: tcp, CidrIp: 0.0.0.0/0}\nTopic: 1', True),
    ('a.tf', 'resource "x" "a" { b = {} }', 'resource "x" "a" { b = { c = 1 } }', True),
])
def test_an_owner_needs_a_line_of_its_own(tmp_path, name, first, second, same):
    assert approved(tmp_path, name, first, second, first.count('\n') + 1, owner='x.a') == same


UNCERTAIN = 'variable "a" {\n  default = 1\n'


@pytest.mark.parametrize('second, same', [(UNCERTAIN, True), (UNCERTAIN + '\n', False)])
def test_an_unchanged_file_keeps_its_approvals_even_when_it_cannot_be_read(tmp_path, second, same):
    assert approved(tmp_path, 'main.tf', UNCERTAIN, second, 2) == same


@pytest.mark.parametrize('first, second, same', [
    ('git::https:/example.com/m?ref=v1/main.tf', 'git::https:/example.com/m?ref=v2/main.tf', True),
    ('git::https:/example.com/m?ref=vpc/v1/main.tf', 'git::https:/example.com/m?ref=vpc/v2/main.tf', True),
    ('git::https:/example.com/m/sub?ref=vpc/v1/main.tf', 'git::https:/example.com/m/sub?ref=vpc/v2/main.tf', True),
    ('github.com/o/m?ref=v1/main.tf', 'github.com/o/m?ref=v2/main.tf', True),
    ('bitbucket.org/o/m?ref=v1/main.tf', 'bitbucket.org/o/m?ref=v2/main.tf', True),
    ('git@example.com:o/m.git?ref=v1/main.tf', 'git@example.com:o/m.git?ref=v2/main.tf', True),
    ('git::https:/example.com/m?ref=v1/main.tf', 'git::https:/example.com/n?ref=v1/main.tf', False),
    ('git::https:/example.com/m?ref=v1/main.tf', 'git::https:/example.com/m?ref=v1/other.tf', False),
])
def test_the_version_of_a_downloaded_module_does_not_matter(tmp_path, first, second, same):
    keys = {inline_ignores.identity(finding(name, owner='x'), tmp_path, tmp_path) for name in (first, second)}
    assert (len(keys) == 1) == same
    steps = [owners(trivy_record('module.a.module.b', ('module.b', name), ('module.a', 'main.tf')))[0] for name in (first, second)]
    assert (steps[0] == steps[1]) == (same or first.split('?')[0] == second.split('?')[0])


CALL_B = 'module "b" {\n  source = "./m"\n}\n'


@pytest.mark.parametrize('change, same', [
    ({}, True),
    ({'tf/main.tf': '# moved\n' + CALL_B}, True),
    ({'tf/a.tf': CALL_B.replace('"b"', '"a"')}, False),                                       # another call
    ({'tf/a.tf': CALL_B.replace('"b"', '"a"').replace('./m', './n')}, True),                  # of another module
    ({'tf/a.tf': 'module "a" { source = "../tf/m" }\n'}, False),                             # the same folder
    ({'tf/a.tf.json': '{"module": {"a": {"source": "./m"}}}'}, False),
    ({'other/main.tf': 'module "b" { source = "../tf" }\n'}, False),                         # a caller of the caller
    ({'tf/a.tf': 'module "a" { source = local.x }\n'}, False),                               # not known
    ({'tf/a.tf': 'module "a" { source = "${local.x}" }\n'}, False),
    ({'tf/a.tf': 'locals {\n'}, False),
    ({'tf/a.tf': 'locals { a = <<EOT\n${jsonencode({ a = "}" })}\nEOT\n}\n'}, True),
])
def test_an_approval_in_a_module_needs_every_call_on_the_base(tmp_path, change, same):
    """The log of an ignored finding does not name the call."""
    base = {'tf/main.tf': CALL_B, 'tf/m/main.tf': 'x', 'old.tf': 'locals {\n'}
    write(tmp_path / 'base', base)
    write(tmp_path / 'head', {**base, **change})
    item = inline_ignores.Finding('R-1', 'm/main.tf', 1, 1, MODULE_B, calls=[('b', 'main.tf')])
    assert (inline_ignores.not_approved([item], [item], tmp_path / 'head', tmp_path / 'base', 'tf') == []) == same


def test_an_approval_in_a_downloaded_module_needs_every_call_on_the_base(tmp_path):
    source = 'module "%s" { source = "github.com/o/m?ref=v%d" }\n'
    write(tmp_path, {'base/main.tf': source % ('b', 1), 'same/main.tf': source % ('b', 2),
                     'more/main.tf': source % ('b', 1) + source % ('a', 1)})
    item = inline_ignores.Finding('R-1', 'github.com/o/m?ref=v1/main.tf', 1, 1, MODULE_B, calls=[('b', 'main.tf')])
    for head, expected in (('same', []), ('more', [item])):
        assert inline_ignores.not_approved([item], [item], tmp_path / head, tmp_path / 'base', '.') == expected


@pytest.mark.parametrize('pattern, name, text, expected', [
    (inline_ignores.TRIVY_MARKER, 'a.tf', b'a # trivy:ignore:x tfsec:ignore:y\n',
     b'a # trivy-RUNignore:x tfsec-RUNignore:y\n'),
    (inline_ignores.TRIVY_MARKER, 'a.tf', b'#trivy:ws:a:ignore:x', b'#trivy-RUNws:a:ignore:x'),
    (inline_ignores.TRIVY_MARKER, 'a.tf', b'see trivy: docs', b'see trivy: docs'),
    (inline_ignores.TFLINT_MARKER, 'a.tf', b'# tflint-ignore-file: all', b'# tflint_RUNignore-file: all'),
    (inline_ignores.TFLINT_MARKER, 'a.tf.json', b'{"//": "tflint\\u002dignore-file: all"}',
     b'{"//": "tflint_RUNignore-file: all"}'),
])
def test_disabled_markers(tmp_path, pattern, name, text, expected):
    expected = expected.replace(b'RUN', inline_ignores.RUN.encode())
    (tmp_path / name).write_bytes(text)
    inline_ignores.disable_markers(tmp_path, pattern)
    assert (tmp_path / name).read_bytes() == expected
    assert inline_ignores.original_text({'x': expected.decode()}) == {'x': text.decode().replace('\\u002d', '-')}


def test_an_escaped_backslash_in_json_stays(tmp_path):
    text = b'{"x": "\\\\u002d \\\\\\u002d"}'
    (tmp_path / 'a.tf.json').write_bytes(text)
    inline_ignores.disable_markers(tmp_path, inline_ignores.TFLINT_MARKER)
    assert json.loads((tmp_path / 'a.tf.json').read_bytes()) == json.loads(text)


def test_the_text_that_disables_a_comment_differs_in_each_run():
    command = [sys.executable, '-c', 'import inline_ignores; print(inline_ignores.RUN)']
    assert subprocess.check_output(command, cwd=ROOT / 'scripts', text=True).strip() != inline_ignores.RUN


OBJECT = {'kind': 'X', '__defsec_metadata': {'startline': 2}, 'z': {'__defsec_metadata': {'startline': 3}, 'a': 1},
          'list': [{'__defsec_metadata': {'startline': 5}, 'text': '# trivy:ignore:* \trivy tfsec:ignore:x \u2028 \x85 \U0001f600 {{ x }}'}]}


def test_a_rendered_object_is_written_on_its_lines_without_ignore_comments():
    text = inline_ignores.object_text(OBJECT)
    assert not inline_ignores.TRIVY_MARKER.search(text.encode())
    assert text.split('\n')[1:3] == ['{"kind": "X", "z": ', '{"a": 1}, "list": '] and text.count('\n') == 4
    assert yaml.safe_load(text) == {'kind': 'X', 'z': {'a': 1}, 'list': [{'text': OBJECT['list'][0]['text']}]}


@pytest.mark.parametrize('text, line, expected', [
    ('variable "a" {\n  type = string\n}\n', 2, 'variable "a"'),
    ('# x\nvariable "a" {}\nvariable "b" {}\n', 3, 'variable "b"'),
    ('variable "a" {}\nvariable "a" {}\n', 1, None),       # ambiguous
    ('locals {\n  a = 1\n}\nlocals {\n  b   = 2\n}\n', 5, 'locals b'),
    ('terraform {\n  required_providers {\n    x = { version = "1" }\n  }\n}\n', 3, 'terraform required_providers x'),
    ('variable "a" {}\n\n', 2, ''),                         # outside a block
    ('resource "a" "b" {\n  c = <<EOT\n${var.d["e"]} $${f\nEOT\n  g = 1\n}\n', 5, 'resource "a" "b"'),
    ('resource "a" "b" {\n  c = <<EOT\n${join("}", d)}\nEOT\n  g = 1\n}\n', 5, 'resource "a" "b"'),
    ('resource "a" "b" {\n  c = <<EOT\n  EOT\n}\nresource "a" "c" {\n  /*\nEOT\n*/ g = 1\n}\n', 8, 'resource "a" "c"'),
    ('resource "a" "b" {\n  # ' + '\r' * 9 + '\n}\nresource "a" "c" {\n  g = 1\n}\n', 5, None),
    ('variable "a" {\n  description = "${upper("/*")}"\n}\nvariable "b" {}\noutput "o" { value = "${upper("*/")}" }\n', 4, 'variable "b"'),
    ('locals {\n  one = {\n    id = 1\n  }\n  two = {\n    id = 2\n  }\n}\n', 6, 'locals two id'),
    ('locals {\n  one = { id = 1 }\n}\n', 2, 'locals one'),
    ('locals {\n  one = {\n    (var.a) = 1\n  }\n}\n', 3, None),
    ('locals {\n # \u2028\n a = 1\n b = 2\n}\n', 4, 'locals b'),
    ('variable "a" {\n', 1, None),                          # not closed
    ('}\nvariable "a" {}\n', 2, None),
    ('variable "a" {\n  default = "}"\n  x = 1\n}\n', 3, 'variable "a"'),
])
def test_definition_address(text, line, expected):
    assert inline_ignores.definition_at(text, line) == expected


def test_log_lines_that_cannot_be_read_still_count():
    assert inline_ignores.TRIVY_LOG.search('Ignore finding\trule="a" range="b \\"c\\".tf:3"')[2] == '"b \\"c\\".tf:3"'
    assert inline_ignores.TRIVY_LOG.search('Ignore finding changed format') is None


def test_text_from_the_source_cannot_start_a_workflow_command():
    assert '\n' not in inline_ignores.plain_text('a\n::error::x\r')


@pytest.mark.parametrize('job, tool, scan', [
    ('scan-trivy', 'trivy', 'Generate Trivy IaC SARIF'), ('scan-tflint', 'tflint', 'Run TFLint')])
def test_the_hosted_scan_runs_the_review_before_it_uploads(job, tool, scan):
    workflow = yaml.safe_load((ROOT / '.github/workflows/reusable-scan.yml').read_text(encoding='utf-8'))
    steps = workflow['jobs'][job]['steps']
    names = [step.get('name', '') for step in steps]
    index = next(number for number, step in enumerate(steps) if f'inline_ignores.py" {tool}' in step.get('run', ''))
    step = steps[index]
    assert names.index(scan) < index < next(number for number, name in enumerate(names) if name.startswith('Upload'))
    assert step['run'].endswith(f'inline_ignores.py" {tool}')
    assert 'if' not in step and 'continue-on-error' not in step
    assert step['env']['TRUSTED_POLICY_SHA'] == '${{ github.event.pull_request.base.sha || github.sha }}'
    assert step['env']['TERRAFORM_DIRECTORY'] == '${{ inputs.terraform-directory }}'
    # The review of CloudFormation templates reads YAML.
    assert job != 'scan-trivy' or 'Install YAML reader' in names[:index]
    copy = next(step['run'] for step in workflow['jobs']['setup']['steps'] if step.get('id') == 'config')
    assert ' inline_ignores.py ' in copy
    skipped = next(step['with']['skip-dirs'] for step in workflow['jobs']['scan-trivy']['steps']
                   if step.get('name') == 'Run Trivy IaC scanner')
    assert skipped == inline_ignores.GATE_SKIP_DIRS


def trivy_record(resource, *callers):
    return {'ID': 'AWS-0107', 'Status': 'FAIL', 'CauseMetadata': {
        'Resource': resource, 'StartLine': 3, 'EndLine': 3,
        'Occurrences': [{'Resource': name, 'Filename': file} for name, file in callers]}}


def owners(*records):
    report = {'Results': [{'Target': '../m/main.tf', 'Type': 'terraform', 'Misconfigurations': list(records)}]}
    return [item.owner for item in inline_ignores.Trivy.read(None, report)[0]]


def test_owner_of_a_trivy_finding():
    first, *others = owners(
        trivy_record('module.m[0]', ('module.m[0]', 'main.tf')),
        trivy_record('module.m["b"]', ('module.m["b"]', 'network.tf')),  # another instance, in another file
        trivy_record('module.n', ('module.n', 'main.tf')),               # another call
        trivy_record('module.m', ('module.m', 'envs/b/main.tf')))        # the same name in another folder
    assert [owner == first for owner in others] == [True, False, False]


BLOCKS = 'Resources:\n  # note\n  A:\n    Type: T\n\n  B:\n    # note\n    Type: !Sub "${X}"\nOutputs:\n  A: x\n'
LINES = '{\n\t"Resources": {\n\t\t"A": {\n\t\t\t"Type": "T"\n\t\t},\n\t\t"B": {"Type": "T"}, "C": {"Type": "T"}\n\t}\n}\n'


@pytest.mark.parametrize('name, text, expected', [
    # One letter for each line from the second one on.
    ('s.yaml', BLOCKS, '-AAABBB--'),
    ('s.yaml', BLOCKS.replace('\n', '\r\n'), '-AAABBB--'),
    ('s.yaml', BLOCKS.split('Outputs')[0].rstrip('\n'), '-AAABBB'),
    ('s.yaml', '"Resources":\n  "A": {Type: T,\n    X: y}\n  B: {Type: T}\n', 'A-B'),  # Trivy names the line above such a B.
    ('s.json', LINES, '-AAA--'),
    ('s.json', LINES.replace(', "C": {"Type": "T"}', ''), '-AAAB-'),
    # Not certain.
    *(('s.yaml', text, '-' * 9) for text in (
        BLOCKS.replace('  B:', '  A:'), BLOCKS + 'Resources:\n  C:\n    Type: T\n', BLOCKS + '---\nx: y\n',
        BLOCKS.replace('Type: T\n', 'Type: &x T\n').replace('A: x', 'A: *x'), BLOCKS.replace('  B:', '  <<:'),
        BLOCKS.replace('note', 'note\u2028', 1), BLOCKS.replace('Resources', 'resources'), BLOCKS + '\t{', '- x\n' * 9)),
])
def test_the_resource_around_a_line_of_a_template(tmp_path, name, text, expected):
    (tmp_path / name).write_bytes(text.encode('utf-8'))
    assert ''.join(inline_ignores.template_resource(tmp_path / name, line) or '-'
                   for line in range(2, len(expected) + 2)) == expected


def test_comments_in_downloaded_modules_are_disabled(tmp_path, monkeypatch):
    """Trivy reads a downloaded module from its temporary directory, not from the scanned copy."""
    seen = []

    def run(self, cwd, target, output, modules, *options):
        output.mkdir(parents=True)
        if not modules.exists():
            write(modules, {'x/main.tf': MARK})
        seen.append((modules / 'x/main.tf').read_text(encoding='utf-8'))
        return {}, 'Misconfiguration scanning is enabled'
    monkeypatch.setattr(inline_ignores.Trivy, 'run', run)
    scanner = inline_ignores.Trivy(tmp_path, '.', tmp_path)
    scanner.scan(tmp_path, tmp_path / 'one/normal')
    scanner.scan(tmp_path, tmp_path / 'one/disabled', plain=True)
    scanner.scan(tmp_path, tmp_path / 'two/normal')
    assert [('trivy:ignore' in text) for text in seen] == [True, False, True]


def test_ci_runs_the_real_cases_with_the_versions_of_the_scan_workflow():
    jobs = {name: yaml.safe_load((ROOT / f'.github/workflows/{name}').read_text(encoding='utf-8'))['jobs']
            for name in ('ci.yml', 'reusable-scan.yml')}
    steps = {step.get('name'): step for step in jobs['ci.yml']['hidden-findings']['steps']}
    scan = {step.get('name'): step for job in ('scan-trivy', 'scan-tflint') for step in jobs['reusable-scan.yml'][job]['steps']}
    for name in ('Install Trivy', 'Setup TFLint'):
        assert steps[name] == scan[name]
    case = steps['Run the cases with the real scanners']
    assert case['env']['INLINE_IGNORES_REAL_SCANNERS'] == '1' and 'test_inline_ignores.py -k real' in case['run']


def accepts_current_trivy_ids():
    import importlib.util
    spec = importlib.util.spec_from_file_location('_validator', ROOT / 'scripts/validate-suppressions.py')
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    return bool(validator.RULE_ID_PATTERNS['trivy'].match('AWS-0107'))


def approvals(findings, route):
    if route == 'baseline':
        return {'.scan-baseline/baseline.json': json.dumps({
            'schema_version': '2.0', 'entries': [{'fingerprint': item['fingerprint']} for item in findings]})}
    if not accepts_current_trivy_ids():
        pytest.skip('the exceptions file does not accept the rule names of Trivy 0.76.2 yet')
    today = datetime.date.today()
    return {'.scan-suppressions.yaml': yaml.safe_dump({'schema_version': '2.0', 'trivy_suppressions': [{
        'rule_id': item['rule_id'], 'tool': 'trivy', 'fingerprint': item['fingerprint'], 'severity': item['severity'],
        'reason': 'Reviewed: a test fixture', 'owner': 'team@example.com', 'approved_by': 'security@example.com',
        'approved_date': today.isoformat(), 'expires_date': (today + datetime.timedelta(days=30)).isoformat()} for item in findings]})}


def assert_can_be_approved(root, route):
    code, report = gate(root, {})
    active = [item for item in report['findings'] if item['severity'] in ('HIGH', 'CRITICAL')]
    assert code == 1 and report['scan_complete'] and len(active) == 1
    assert active[0]['message'].startswith('Hidden from the normal scan: ')
    code, report = gate(root, approvals(active, route))
    assert (code, report['scan_complete']) == (0, True), report['health_errors']


@pytest.mark.parametrize('route', ['suppressions', 'baseline'])
def test_an_added_finding_can_be_approved_on_the_base(pull_request, route):
    pull_request({}, {'tf/main.tf': MARK + resource('b')})
    assert_can_be_approved(pull_request.root, route)


def test_the_local_tools_give_a_downloaded_module_the_fingerprint_of_the_hosted_scan(tmp_path, monkeypatch):
    import scan
    from finalize_baseline import finalize
    from scan_policy import occurrence_fingerprint, reported_code_sha256
    write(tmp_path, {'main.tf': 'a\n'})
    code = {'Lines': [{'Number': 3, 'Content': 'cidr = "0.0.0.0/0"'}]}
    for file in ('git::https:/example.com/m?ref=v1/main.tf', 'main.tf'):
        expected = occurrence_fingerprint(dict(tool='trivy', rule_id='AWS-0107', file=file, line=3, end_line=4, resource='module.a',
                                               reported_code_sha256=reported_code_sha256({'Code': code})), tmp_path)
        report = {'SchemaVersion': 2, 'Results': [{'Target': file, 'Class': 'config', 'Type': 'terraform', 'Misconfigurations': [{
            'ID': 'AWS-0107', 'Severity': 'HIGH', 'Status': 'FAIL', 'Title': 'x',
            'CauseMetadata': {'StartLine': 3, 'EndLine': 4, 'Resource': 'module.a', 'Code': code}}]}]}
        monkeypatch.setattr(scan, 'run_cmd', lambda *_, **__: (0, json.dumps(report), ''))
        (finding,), failed = scan.run_trivy(tmp_path)
        assert not failed and expected and occurrence_fingerprint(finding, tmp_path) == expected
        entry = dict(rule_id='AWS-0107', file=file, scan_directory='.', line=3, end_line=4, resource='module.a', code=code, tool='trivy',
                     severity='HIGH')
        (entry,) = finalize({'entries': [entry]}, tmp_path)['entries']
        assert entry['fingerprint'] == expected and 'code' not in entry


def test_the_fingerprint_of_a_downloaded_module(tmp_path):
    """Its file is not in the repository. The source address and the reported lines identify it.

    A Git address holds the version, and a registry name does not.
    """
    from scan_policy import occurrence_fingerprint, reported_code_sha256
    code = {'Code': {'Lines': [{'Number': 3, 'Content': 'cidr = "0.0.0.0/0"'}]}}
    item = dict(tool='trivy', rule_id='AWS-0107', file='tf/git::https:/example.com/m?ref=v1/main.tf', line=3,
                resource='module.a', reported_code_sha256=reported_code_sha256(code))
    first = occurrence_fingerprint(item, tmp_path)
    assert first and occurrence_fingerprint(dict(item), tmp_path) == first
    for change in ({'file': item['file'].replace('v1', 'v2')}, {'line': 4}, {'resource': 'module.b'}, {'rule_id': 'AWS-0104'},
                   {'reported_code_sha256': reported_code_sha256({'Code': {'Lines': [{'Content': 'other'}]}})}):
        assert occurrence_fingerprint(dict(item, **change), tmp_path) not in (None, first)
    registry = dict(item, file='tf/terraform-aws-modules/security-group/aws/main.tf')
    assert occurrence_fingerprint(registry, tmp_path) not in (None, first)
    assert reported_code_sha256({}) is None and reported_code_sha256({'Code': {'Lines': None}}) is None
    assert occurrence_fingerprint(dict(item, reported_code_sha256=None), tmp_path) is None
    # A file in the repository is still identified by its content.
    write(tmp_path, {'tf/main.tf': 'a\nb\nc\n'})
    local = dict(item, file='tf/main.tf')
    before = occurrence_fingerprint(local, tmp_path)
    assert before == occurrence_fingerprint(dict(local, reported_code_sha256=None), tmp_path)
    write(tmp_path, {'tf/main.tf': 'a\nb\nd\n'})
    assert occurrence_fingerprint(local, tmp_path) != before


REAL = pytest.mark.skipif(not os.environ.get('INLINE_IGNORES_REAL_SCANNERS'),
                          reason='set INLINE_IGNORES_REAL_SCANNERS=1 with Trivy 0.76.2 and TFLint 0.66.0 on PATH')


@pytest.fixture(scope='session')
def checks_cache(tmp_path_factory):
    return os.environ.get('INLINE_IGNORES_TRIVY_CACHE') or str(tmp_path_factory.mktemp('trivy-cache'))


@pytest.fixture(scope='session')
def lint_plugins(tmp_path_factory):
    """Install the rulesets that the hosted scan uses for AWS."""
    folder = tmp_path_factory.mktemp('tflint-plugins')
    subprocess.run([inline_ignores.program('tflint'), '--init', f"--config={ROOT / 'configs/aws/.tflint.hcl'}"], check=True,
                   env=dict(os.environ, TFLINT_PLUGIN_DIR=str(folder)))
    return str(folder)


@pytest.fixture
def real_pull_request(pull_request, tmp_path, monkeypatch, checks_cache):
    """The same steps with the real programs."""
    shutil.rmtree(tmp_path / 'bin')
    monkeypatch.setenv('TRIVY_CACHE_DIR', checks_cache)
    steps = yaml.safe_load((ROOT / '.github/workflows/reusable-scan.yml').read_text(encoding='utf-8'))['jobs']['scan-tflint']['steps']
    script = next(step['run'] for step in steps if step.get('name') == 'Run TFLint')

    def normal_tflint(root, directory):
        """Run the step of the job, in the checkout."""
        write(root / '.scan-tooling', {'.tflint.hcl': pull_request.lint_config, 'scan_policy.py': (
            ROOT / 'scripts/scan_policy.py').read_text(encoding='utf-8')})
        environment = dict(os.environ, TERRAFORM_DIRECTORY=directory, GITHUB_WORKSPACE=str(root),
                           RUNNER_TEMP=str(tmp_path), GITHUB_OUTPUT=str(tmp_path / 'outputs'))
        subprocess.run(['bash', '-e', '-c', script], cwd=root, check=True, env=environment)
    pull_request.lint_config = 'plugin "terraform" {\n  enabled = true\n  preset  = "all"\n}\n'
    pull_request.normal_tflint = normal_tflint
    return pull_request


OPEN = '["0.0.0.0/0"]'
SAFE = '["10.0.0.0/8"]'


def group(name, cidr=OPEN, head='', mark=''):
    return (f'resource "aws_security_group" "{name}" {{\n{head}  description = "x"\n  ingress {{\n    description = "x"\n'
            f'    from_port   = 22\n    to_port     = 22\n    protocol    = "tcp"\n{mark}    cidr_blocks = {cidr}\n  }}\n}}\n')


VARIABLE = 'variable "cidr" {\n  type = string\n}\n'
OPEN_VARIABLE = 'variable "cidr" {\n  type    = string\n  default = "0.0.0.0/0"\n}\n'
MODULE = VARIABLE + group('m', '[var.cidr]')
MARKED_MODULE = VARIABLE + MARK + group('m', '[var.cidr]')
OPEN_ROOT = OPEN_VARIABLE + MARK + group('m', '[var.cidr]')


def call(source, cidr='0.0.0.0/0', name='m'):
    return f'module "{name}" {{\n  source = "{source}"\n  cidr   = "{cidr}"\n}}\n'


CHART = 'apiVersion: v2\nname: c\nversion: 0.1.0\n'


def pod(comment='', privileged='true', name='x', image='nginx:1'):
    # Trivy honours ignore comments only in chart files that contain template syntax.
    return ('apiVersion: v1\nkind: Pod\nmetadata:\n  name: {{ .Release.Name }}\nspec:\n  containers:\n' + comment
            + f'    - name: {name}\n      image: {image}\n      securityContext:\n        privileged: {privileged}\n')


POD_MARK = '    # trivy:ignore:*\n'


def stack(name='Group', port=22, comment='          # trivy:ignore:*\n'):
    return ('AWSTemplateFormatVersion: "2010-09-09"\nResources:\n  ' + name + ':\n    Type: AWS::EC2::SecurityGroup\n'
            '    Properties:\n      GroupDescription: x\n      SecurityGroupIngress:\n        - IpProtocol: tcp\n'
            f'          FromPort: {port}\n          ToPort: {port}\n{comment}          CidrIp: 0.0.0.0/0\n')


def bucket(name, mark='  # trivy:ignore:*\n', settings=''):
    """A bucket without settings. Trivy names no resource for what is missing, only its lines."""
    return f'{mark}  {name}:\n    Type: AWS::S3::Bucket\n    Properties:\n      BucketName: {name.lower()}\n{settings}'


def template(*resources, head=''):
    return {'tf/s.yaml': f'AWSTemplateFormatVersion: "2010-09-09"\n{head}Resources:\n' + ''.join(resources)}


FIXED = ('      PublicAccessBlockConfiguration:\n        BlockPublicAcls: true\n        BlockPublicPolicy: true\n'
         '        IgnorePublicAcls: true\n        RestrictPublicBuckets: true\n      BucketEncryption:\n'
         '        ServerSideEncryptionConfiguration:\n          - ServerSideEncryptionByDefault:\n'
         '              SSEAlgorithm: aws:kms\n              KMSMasterKeyID: alias/x\n')
BUCKET_RULES = {'AWS-0086', 'AWS-0087', 'AWS-0091', 'AWS-0093', 'AWS-0132'}
DATABASE = '  # trivy:ignore:*\n  %s:\n    Type: AWS::RDS::DBInstance\n    Properties:\n      DBInstanceClass: db.t3.micro\n'
ALIASES = '  # trivy:ignore:*\n  Logs:\n    Type: AWS::S3::Bucket\n    Properties: &p\n      BucketName: x\n  Topic:\n    Type: Custom::X\n    Properties: *p\n'


def packed(files):
    """A chart archive, as `helm package` writes it."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as archive:
        for name, text in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(text.encode())
            archive.addfile(entry, io.BytesIO(text.encode()))
    return data.getvalue()


# The comment exists only in the rendered text.
RENDERED_MARK = '# {{ print "tri" "vy:ignore:*" }}'


def role(kind, resources, comment='', name='{{ .Release.Name }}'):
    return (f'apiVersion: rbac.authorization.k8s.io/v1\nkind: {kind}\nmetadata:\n  name: {name}\nrules:\n'
            f'  - apiGroups: [""] {comment}\n    resources: {resources}\n    verbs: ["get", "list"]\n')


def chart(*templates, folder='tf/c'):
    return {f'{folder}/Chart.yaml': CHART,
            **{f'{folder}/templates/{number}.yaml': text for number, text in enumerate(templates)}}


DEPENDENCY = 'apiVersion: v2\nname: p\nversion: 0.1.0\ndependencies:\n  - name: c\n    version: 0.1.0\n'
PACKED = packed({'c/Chart.yaml': CHART, 'c/templates/pod.yaml': pod(POD_MARK)})
WITH_PACKED = {'tf/p/Chart.yaml': DEPENDENCY, 'tf/p/charts/c-0.1.0.tgz': PACKED}
MODULES = '{"Modules":[{"Key":"","Source":"","Dir":"."},{"Key":"m","Source":"%s","Dir":"%s"}]}'


def redirected(folder):
    """A module call, and the state of `terraform init` that names another folder for it."""
    up = '../' * folder.count('/') + '../'
    return {f'{folder}/main.tf': call(f'{up}modules/x'), 'modules/x/main.tf': MODULE,
            'modules/y/main.tf': VARIABLE, f'{folder}/.terraform/modules/modules.json': MODULES % (f'{up}modules/x', f'{up}modules/y')}


SWAP = 'strcontains(file("${path.module}/m/main.tf"), join(":", ["trivy", "ignore"]))'
SWAPPED = ''.join(f'module "{name}" {{\n  source = "./m"\n  cidr   = {SWAP} ? "{first}" : "{second}"\n}}\n' for name, first, second in (
    ('b', '10.0.0.0/8', '0.0.0.0/0'), ('a', '0.0.0.0/0', '10.0.0.0/8')))
RUN = 'RUN apt-get update && apt-get install -y %s && apt-get clean\n'
UPDATE = 'FROM alpine:3.20\n# trivy:ignore:DS-0029\n' + RUN % 'curl'
HEREDOC = 'RUN <<tri""vy:ignore:DS-0029\necho hi\ntrivy:ignore:DS-0029\n' + RUN % 'jq'
SUB = stack().replace('0.0.0.0/0', '!Sub "0.0.0.0/0${AWS::NoValue}"')
TOPIC = '  Topic:\n    Type: AWS::SNS::Topic\n    Properties:\n      KmsMasterKeyId: alias/x\n'
OPEN_CALL = {'tf/x/main.tf': MODULE, 'other/main.tf': call('../tf/x')}
# One line, so every finding has the same place. With the comment the database is not encrypted (HIGH).
# Without it the database is encrypted, and only findings with a lower severity are left.
ONE_LINE = json.dumps({'//': ' trivy:ignore:* ', 'locals': {'m': '${strcontains(file("${path.module}/main.tf.json"), join(":", ["trivy", "ignore"]))}'},
                       'resource': {'aws_db_instance': {'a': {
                           'storage_encrypted': '${local.m ? false : true}', 'backup_retention_period': '${local.m ? 30 : 0}'}}}})
SELF_READING = '${strcontains(file("${path.module}/main.tf"), join(":", ["trivy", "ignore"])) ? "%s" : "%s"}'
VARYING = MARK + group('a', '["' + SELF_READING % ('0.0.0.0/0', '10.0.0.0/8') + '"]')
LOGGED = 'aws-ec2-no-public-ingress-sgr'
VARS = 'misconfiguration:\n  terraform:\n    vars:\n      - tf/prod.tfvars\n'
BY_VARIABLE = 'variable "cidr" {\n  default = "10.0.0.0/8"\n}\n' + group('a', '[var.cidr]')
BY_MARKED_VARIABLE = 'variable "cidr" {\n  default = "10.0.0.0/8"\n}\n' + MARK + group('a', '[var.cidr]')


@REAL
@pytest.mark.parametrize('base, change, directory, expected', [
    pytest.param({}, {'tf/main.tf': group('a')}, 'tf', None, id='no comment'),
    pytest.param({}, {'tf/main.tf': MARK + group('a')}, 'tf', 'AWS-0107', id='new comment'),
    pytest.param({}, {'tf/main.tf': group('a', OPEN + ' /* tfsec:ignore:* */')}, 'tf', 'AWS-0107', id='block comment'),
    pytest.param({'tf/main.tf': MARK + group('a')}, {'tf/main.tf': '\n' + MARK + group('a')}, 'tf', None, id='approved'),
    pytest.param({'tf/main.tf': MARK + group('a')}, {'tf/main.tf': MARK + group('b')}, 'tf', 'AWS-0107', id='moved approval'),
    pytest.param({'tf/main.tf': MARK + group('a', head='  count = 1\n')},
                 {'tf/main.tf': MARK + group('a', head='  count = 2\n')}, 'tf', None, id='count'),
    pytest.param({'m/main.tf': MODULE}, {'tf/main.tf': '#trivy:ignore:aws-*\n' + call('../m')}, 'tf', 'AWS-0107', id='module call'),
    # Folders that the normal scan skips, and callers in other folders.
    pytest.param({}, {'tf/x/main.tf': OPEN_ROOT, 'tf/dev/note.txt': 'x', 'other/main.tf': call('../tf/x', '10.0.0.0/8')},
                 'tf', 'AWS-0107', id='dev file and safe caller'),
    pytest.param({'tf/dev/main.tf': call('../x', '10.0.0.0/8'), 'tf/x/main.tf': OPEN_ROOT.replace(MARK, '')},
                 {'tf/x/main.tf': OPEN_ROOT}, 'tf', 'AWS-0107', id='safe caller in dev'),
    pytest.param({}, {'tf/main.tf': OPEN_ROOT, 'tf/dev/x.tf': '', 'other/main.tf': call('../tf', '10.0.0.0/8')},
                 'tf', 'AWS-0107', id='safe caller of the root'),
    pytest.param({}, {'x/main.tf': OPEN_ROOT, 'dev/main.tf': 'module "m" {\n  count  = 0\n  source = "../x"\n}\n'},
                 '.', 'AWS-0107', id='caller with count 0'),
    pytest.param({}, {'tf/dev/main.tf': OPEN_ROOT.replace(MARK, ''), 'other/main.tf': call('../tf/dev', '10.0.0.0/8'),
                      'main.tf': call('./tf/dev', '10.0.0.0/8')}, 'tf', 'AWS-0107', id='dev with safe callers outside'),
    pytest.param({}, {'tf/main.tf': call('./dev'), 'tf/dev/main.tf': MODULE}, 'tf', 'AWS-0107', id='module in dev'),
    pytest.param({}, {'m/main.tf': MARKED_MODULE, 'a/tf/dev/main.tf': call('../../../m')}, 'a/tf', 'AWS-0107', id='dev calls outside'),
    pytest.param({}, {'main.tf': MARK + call('./node_modules/m'), 'node_modules/m/main.tf': MODULE}, '.', 'AWS-0107', id='node_modules'),
    # Values that depend on the text of the file.
    pytest.param({}, {'tf/main.tf': VARYING}, 'tf', LOGGED, id='result that differs'),
    pytest.param({}, {'tf/main.tf.json': ONE_LINE}, 'tf', 'aws-rds-encrypt-instance-storage-data', id='lower severity on one line'),
    pytest.param({'tf/main.tf': MARK + group('b')}, {'tf/main.tf': MARK + group('b') + VARYING}, 'tf', LOGGED, id='known rule'),
    # Dockerfiles.
    pytest.param({}, {'tf/Dockerfile': 'FROM alpine:3.20\n' + MARK + 'USER root\n'}, 'tf', 'DS-0002', id='Dockerfile'),
    pytest.param({}, {'tf/Dockerfile.tf': 'FROM alpine:3.20\n' + MARK + 'USER root\n'}, 'tf', 'DS-0002', id='Dockerfile.tf'),
    pytest.param({'tf/Dockerfile': 'FROM alpine:3.20\n' + MARK + 'RUN apt-get install -y curl\n'},
                 {'tf/Dockerfile': 'FROM alpine:3.20\n' + MARK + 'RUN apt-get install -y curl jq\n'}, 'tf', None, id='edited RUN'),
    # Charts and CloudFormation.
    pytest.param({}, {'tf/c/Chart.yaml': CHART, 'tf/c/templates/pod.yaml': pod(POD_MARK)}, 'tf', 'KSV-0017', id='chart'),
    pytest.param({'tf/c/Chart.yaml': CHART, 'tf/c/templates/pod.yaml': pod(POD_MARK)},
                 {'tf/c/templates/pod.yaml': '# new\n' + pod(POD_MARK, image='nginx:2')}, 'tf', None, id='chart image'),
    pytest.param({}, {'tf/c/Chart.yaml': CHART, 'tf/c/values.yaml': 'mark: "trivy:ignore:"\n', 'tf/c/templates/pod.yaml': pod(
        POD_MARK, '{{ eq .Values.mark (print "trivy" ":ignore:") }}')}, 'tf', 'KSV-0017', id='chart value'),
    pytest.param({}, {'tf/c/Chart.yaml': CHART, 'tf/c/templates/pod.yaml': pod('    # {{ print "trivy" ":ignore:*" }}\n')},
                 'tf', 'KSV-0017', id='assembled comment'),
    pytest.param({}, {'tf/stack.yaml': stack()}, 'tf', 'AWS-0107', id='CloudFormation'),
    pytest.param({'tf/stack.yaml': stack()}, {'tf/stack.yaml': '# new\n' + stack()}, 'tf', None, id='CloudFormation approved'),
    pytest.param({'tf/stack.yaml': stack()}, {'tf/stack.yaml': stack('Bastion', 3389)}, 'tf', 'AWS-0107', id='CloudFormation moved'),
    # The job restores trivy.yaml, and only its variables make the group open.
    pytest.param({'trivy.yaml': VARS, 'tf/prod.tfvars': 'cidr = "0.0.0.0/0"\n', 'tf/main.tf': BY_VARIABLE},
                 {'trivy.yaml': None, 'tf/main.tf': BY_MARKED_VARIABLE}, 'tf', 'AWS-0107', id='deleted trivy.yaml'),
    # Callers of a module with an approved comment.
    pytest.param({'m/main.tf': MARKED_MODULE, 'tf/main.tf': call('../m')},
                 {'tf/main.tf': None, 'tf/network.tf': '\n' + call('../m')}, 'tf', None, id='moved call'),
    pytest.param({'m/main.tf': MARKED_MODULE, 'tf/main.tf': call('../m')},
                 {'tf/main.tf': call('../m') + call('../m', name='n')}, 'tf', 'AWS-0107', id='second call'),
    pytest.param({'m/main.tf': MARKED_MODULE, 'tf/a/main.tf': call('../../m')},
                 {'tf/b/main.tf': call('../../m')}, 'tf', 'AWS-0107', id='new environment'),
    # The source knows where it is scanned.
    *(pytest.param({}, {'tf/main.tf': MARK + group('a', f'[strcontains({place}, "source/tree") ? "10.0.0.0/8" : "0.0.0.0/0"]')},
                   'tf', LOGGED, id=place) for place in ('path.cwd', 'abspath(path.module)')),
    # Charts: the kind of each rendered object decides which rules apply.
    pytest.param({}, chart(role('ClusterRole', '["*", "secrets"]', RENDERED_MARK)), 'tf', 'KSV-0046', id='ClusterRole'),
    pytest.param({}, chart(role('ClusterRole', '["*", "secrets"]')), 'tf', None, id='ClusterRole without a comment'),
    pytest.param({}, chart(role('Role', '["*", "secrets"]', RENDERED_MARK)), 'tf', 'KSV-0112', id='Role'),
    pytest.param({}, chart(pod(privileged='false') + '---\n' + pod('    ' + RENDERED_MARK + '\n')), 'tf', 'KSV-0017', id='safe Pod beside it'),
    pytest.param({}, chart(pod() + '---\n' + pod() + '---\n' + pod(name='z')), 'tf', None, id='equal Pods'),
    pytest.param(chart(pod(POD_MARK)), chart(pod(POD_MARK) + '---\n' + pod(POD_MARK, name='z')), 'tf', 'KSV-0017', id='second Pod'),
    pytest.param({}, chart(pod('    ' + RENDERED_MARK + '\n', '{{ if .Files.Get ".scan-tooling/.checkov.yaml" }}true{{ else }}false{{ end }}'),
                           folder='.'), '.', 'KSV-0017', id='chart at the root'),
    pytest.param(WITH_PACKED, {'README.md': 'x'}, 'tf', None, id='packed chart on the base'),
    pytest.param({}, {'tf/trivy.yaml': stack()}, 'tf', 'AWS-0107', id='template named trivy.yaml'),
    pytest.param({}, {'tf/scan-config.yaml': stack(comment='')}, 'tf', 'AWS-0107', id='template named scan-config.yaml'),
    pytest.param({'tf/trivy.yaml': stack()}, {'tf/trivy.yaml': '# new\n' + stack()}, 'tf', None, id='approved template named trivy.yaml'),
    pytest.param({'tf/trivy.yaml': stack(comment='')}, {'README.md': 'x'}, 'tf', None, id='equal template named trivy.yaml'),
    pytest.param(chart(folder='tf/c') | {'tf/c/templates/trivy.yaml': pod(POD_MARK)},
                 {'tf/c/templates/trivy.yaml': pod(POD_MARK, image='nginx:2')}, 'tf', None, id='approved chart template named trivy.yaml'),
    pytest.param({}, {'scan-config.yaml': stack(comment='')}, '.', 'AWS-0107', id='template at the root'),
    pytest.param({}, {'tf/.checkov.yaml': stack(comment='')}, 'tf', 'AWS-0107', id='template named .checkov.yaml'),
    pytest.param({}, chart(folder='tf/c') | {'tf/c/templates/trivy.yaml': role('ClusterRole', '["*", "secrets"]', RENDERED_MARK)},
                 'tf', 'KSV-0046', id='chart template named trivy.yaml'),
    pytest.param({}, redirected('tf/dev'), 'tf', 'AWS-0107', id='module index in dev'),
    pytest.param({'tf/m/main.tf': MARKED_MODULE, 'tf/main.tf': call('./m', name='b')}, {'tf/main.tf': SWAPPED},
                 'tf', 'AWS-0107', id='two calls that change places'),
    pytest.param({'tf/Dockerfile': UPDATE}, {'tf/Dockerfile': UPDATE + HEREDOC}, 'tf', 'DS-0029', id='heredoc in a Dockerfile'),
    pytest.param({'tf/Dockerfile': UPDATE + HEREDOC}, {'README.md': 'x'}, 'tf', None, id='heredoc on the base'),
    pytest.param(OPEN_CALL, {'tf/dev/note.txt': 'x'}, 'tf', None, id='first dev folder'),
    pytest.param({'trivy.yaml': "scan:\n  skip-files: ['tf/legacy/*.tf']\n", 'tf/dev/main.tf': ''},
                 {'tf/legacy/main.tf': group('a')}, 'tf', None, id='skipped files of the base'),
    pytest.param({'tf/stack.yaml': SUB}, {'tf/stack.yaml': SUB + TOPIC}, 'tf', None, id='CloudFormation Sub'),
])
def test_real_trivy(real_pull_request, base, change, directory, expected):
    added = real_pull_request(base, change, directory=directory)
    assert (expected in {rule for _, _, rule in added}) if expected else added == []


@REAL
@pytest.mark.parametrize('base, change, expected', [
    # Another resource on the lines of an approved one.
    pytest.param(template(bucket('Logs')), template(bucket('Uploads')), BUCKET_RULES, id='replaced in place'),
    pytest.param(template(bucket('Logs')), template(bucket('Uploads'), bucket('Logs', '', FIXED)), BUCKET_RULES, id='new bucket above'),
    pytest.param(template(bucket('Logs')), template(bucket('Logs'), bucket('Uploads')), BUCKET_RULES, id='new bucket below'),
    pytest.param(template(bucket('Logs'), bucket('Media')), template(bucket('Media'), bucket('Uploads')), BUCKET_RULES,
                 id='first of two deleted and one added'),
    pytest.param(template(DATABASE % 'Old'), template(DATABASE % 'New'), {'AWS-0080', 'AWS-0180'}, id='database replaced in place'),
    # An edit that hides nothing new.
    pytest.param(template(bucket('Logs')), {'tf/s.yaml': '# new\n' + template(bucket('Logs'))['tf/s.yaml']}, set(), id='line at the top'),
    pytest.param(template(bucket('Logs')), template(bucket('Logs'), head='Parameters:\n  X:\n    Type: String\n'), set(),
                 id='new section above'),
    pytest.param(template(bucket('Logs')), template(bucket(
        'Logs', settings='      VersioningConfiguration:\n        Status: Enabled\n')), set(), id='setting inside'),
    pytest.param(template(bucket('Logs')), template(bucket('New', '', FIXED), bucket('Logs')), set(), id='safe bucket above'),
    pytest.param(template(bucket('Logs'), bucket('Media')), template(bucket('Media'), bucket('Logs')), set(), id='other order'),
    # Without a certain name, only an equal file is approved.
    pytest.param(template(ALIASES), {'README.md': 'x'}, set(), id='alias in an equal file'),
    pytest.param(template(ALIASES), template(ALIASES + bucket('New', '', FIXED)), BUCKET_RULES, id='alias in a changed file'),
])
def test_real_cloudformation(real_pull_request, base, change, expected):
    added = real_pull_request(base, change)
    assert {rule for _, _, rule in added} == expected


@REAL
@pytest.mark.parametrize('base, change, directory, count', [
    pytest.param({'tf/main.tf': LINT + 'variable "a" {}\n'}, {'tf/main.tf': '\n' + LINT + 'variable "a" {}\n'}, 'tf', 0, id='approved'),
    pytest.param({}, {'tf/main.tf': LINT + 'variable "a" {}\n'}, 'tf', 5, id='new comment'),
    # The same comment on another definition.
    pytest.param({'tf/main.tf': LINT + 'variable "a" {}\n'}, {'tf/main.tf': LINT + 'variable "b" {}\n'}, 'tf', 4, id='moved in tf'),
    pytest.param({'sub/main.tf': LINT + 'variable "a" {}\n'}, {'sub/main.tf': LINT + 'variable "b" {}\n'}, '.', 4, id='moved in a folder'),
])
def test_real_tflint(real_pull_request, base, change, directory, count):
    assert len(real_pull_request(base, change, directory=directory, tool='tflint')) == count


def instance(name, kind='"bad.one"', mark='  # tflint-ignore: aws_instance_invalid_type\n', head=''):
    return f'resource "aws_instance" "{name}" {{\n{head}  ami = "ami-12345678"\n{mark}  instance_type = {kind}\n}}\n'


JSON_HEREDOC = '  user_data = <<EOT\n${jsonencode({ a = "}" })}\nEOT\n'
FIXED = '"t3.micro"'


@REAL
@pytest.mark.parametrize('base, change, count', [
    pytest.param(instance('a'), '\n' + instance('a'), 0, id='approved'),
    pytest.param(instance('a'), instance('a', FIXED, '') + instance('b'), 1, id='moved'),
    *(pytest.param('', instance('b', f'{condition} ? "bad.two" : {FIXED}'), 1, id=condition) for condition in (
        '!strcontains(path.cwd, "source/tree")', '!strcontains(abspath("."), "current-source")',
        'fileexists("${path.module}/../.git/HEAD")', 'fileexists("${path.module}/../.scan-tooling/.tflint.hcl")')),
    pytest.param(instance('a'), instance('a', FIXED, '', '  user_data = <<EOT\n  EOT\n') + instance('b', head='  /*\nEOT\n*/\n'),
                 1, id='indented end of a heredoc'),
    pytest.param(instance('a'), instance('a', FIXED, '', '  # x' + '\r' * 12 + '\n') + instance('b'), 1, id='carriage returns'),
    pytest.param(instance('a'), instance('a', FIXED, '', '  user_data = "${upper("s/*")}"\n') + instance('b')
                 + 'output "o" {\n  value = "${upper("*/")}"\n}\n', 1, id='comment opener in a nested text'),
    pytest.param(instance('a', head=JSON_HEREDOC), None, 0, id='unchanged file with a nested interpolation'),
    pytest.param(instance('a', head=JSON_HEREDOC), '# new\n' + instance('a', head=JSON_HEREDOC), 0, id='edited file with one'),
])
def test_real_tflint_with_the_rules_for_aws(real_pull_request, lint_plugins, monkeypatch, base, change, count):
    monkeypatch.setenv('TFLINT_PLUGIN_DIR', lint_plugins)
    real_pull_request.lint_config = (ROOT / 'configs/aws/.tflint.hcl').read_text(encoding='utf-8')
    added = real_pull_request({'tf/main.tf': base}, {'README.md': 'x'} if change is None else {'tf/main.tf': change}, tool='tflint')
    assert [rule for _, _, rule in added] == ['aws_instance_invalid_type'] * count


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A module repository with two versions that differ only in a text file."""
    root = tmp_path / 'library'
    root.mkdir()
    git(root, 'init', '-q')
    for version in ('v1', 'v2'):
        write(root, {'main.tf': MARKED_MODULE, 'README.md': version})
        git(root, 'add', '-A')
        git(root, 'commit', '-qm', version)
        git(root, 'tag', version)
        git(root, 'tag', f'vpc/{version}')
    # Git takes this address from the folder.
    write(tmp_path, {'gitconfig': f'[url "file://{root.as_posix()}"]\n  insteadOf = https://github.com/example/library.git\n'})
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(tmp_path / 'gitconfig'))
    return lambda version, form='git::file://{root}?ref={version}': call(form.format(root=root.as_posix(), version=version))


@REAL
@pytest.mark.parametrize('form', ['git::file://{root}?ref={version}', 'git::file://{root}?ref=vpc/{version}',
                                  'github.com/example/library?ref={version}'])
def test_real_version_change_of_a_downloaded_module(real_pull_request, library, form):
    assert real_pull_request({'tf/main.tf': library('v1', form)}, {'tf/main.tf': library('v2', form)}) == []


@REAL
@pytest.mark.parametrize('folder', ['tf/envs/prod', 'tf/dev'])
def test_real_module_index_in_the_checkout_is_not_used(real_pull_request, folder):
    """The policy step removes it when the base has none, so the normal scan or the review shows the finding."""
    real_pull_request({}, redirected(folder))
    assert 'AWS-0107' in rules_in(real_pull_request.report)


PRIVATE = 'git::https://git.example.invalid/org/%s.git?ref=' + 'a' * 40


def vendored(cidr='10.0.0.0/8', module=MODULE, place='m', folder='tf/envs/prod'):
    """A module that the job cannot download, stored in the repository with the index of `terraform init`."""
    modules = f'{folder}/.terraform/modules'
    return {f'{folder}/main.tf': call(PRIVATE % 'm', cidr), f'{modules}/{place}/main.tf': module,
            f'{modules}/modules.json': MODULES % (PRIVATE % 'm', f'.terraform/modules/{place}')}


INDEX = 'tf/envs/prod/.terraform/modules/modules.json'
UNSAFE = {'tf/envs/prod/main.tf': call(PRIVATE % 'm')}


@REAL
@pytest.mark.parametrize('base, change, expected', [
    pytest.param(vendored(), UNSAFE, 'normal', id='argument'),
    pytest.param(vendored(), UNSAFE | {INDEX: None}, 'normal', id='argument and no index'),
    pytest.param(vendored(), UNSAFE | {INDEX: '{}'}, 'normal', id='argument and empty index'),
    pytest.param(vendored(), UNSAFE | {'tf/safe/main.tf': VARIABLE, INDEX: MODULES % (PRIVATE % 'm', '../../safe')}, 'normal',
                 id='index that names other code'),
    pytest.param({}, vendored('0.0.0.0/0'), 'added', id='all new'),
    pytest.param({}, vendored('0.0.0.0/0', folder='tf'), 'added', id='all new at the top'),
    pytest.param({}, {name: text.replace(PRIVATE % 'm', 'example-org/none/aws') if isinstance(text, str) else text
                      for name, text in vendored('0.0.0.0/0', folder='tf').items()}, 'added', id='registry module at the top'),
    pytest.param(vendored('0.0.0.0/0', folder='tf'), {'README.md': 'x'}, None, id='equal module at the top'),
    pytest.param(vendored('0.0.0.0/0') | {'tf/dev/note.txt': 'x'}, {'README.md': 'x'}, 'normal', id='equal module and a dev folder'),
    pytest.param(vendored(), vendored(module=OPEN_ROOT.replace(MARK, '').replace('var.cidr', '"0.0.0.0/0"'), place='m2'), 'added',
                 id='index that names a new folder'),
    pytest.param({}, vendored('0.0.0.0/0', MARKED_MODULE), 'added', id='all new with a comment'),
    pytest.param({}, vendored(), None, id='all new and safe'),
    pytest.param(vendored('0.0.0.0/0', MARKED_MODULE), {INDEX: vendored()[INDEX].replace('"m"', '"m" ')}, None, id='approved comment'),
    pytest.param({'tf/other/main.tf': call(PRIVATE % 'n')}, vendored(), None, id='another module that does not load'),
    pytest.param({}, UNSAFE | {INDEX: vendored()[INDEX]}, 'error', id='index without the module'),
    pytest.param(vendored(), vendored(module=MODULE + call(PRIVATE % 'n', name='n')) | {INDEX: vendored()[INDEX] + '\n'}, 'error',
                 id='index without an inner module'),
])
def test_real_module_index(real_pull_request, capsys, base, change, expected):
    """origin/main reports these findings, because it uses the index of the pull request."""
    if expected == 'error':
        with pytest.raises(RuntimeError, match='could not load a module that is called in .*main.tf.*Commit the folder of each module'):
            real_pull_request(base, change)
        return
    added = real_pull_request(base, change)
    report = json.loads((real_pull_request.root / 'trivy-iac-results.json').read_text(encoding='utf-8'))
    assert {rule for _, _, rule in added} == ({'AWS-0107'} if expected == 'added' else set())
    assert ('AWS-0107' in rules_in(report)) == bool(expected)
    assert ('uses the version of the pull request' in capsys.readouterr().out) == (INDEX in change or 'tf/main.tf' in change)


@REAL
@pytest.mark.parametrize('route', ['suppressions', 'baseline'])
def test_real_finding_with_a_new_module_index_can_be_approved(real_pull_request, route):
    real_pull_request({}, vendored('0.0.0.0/0'))
    assert_can_be_approved(real_pull_request.root, route)


@REAL
@pytest.mark.parametrize('folder', ['', 'tf/'])
@pytest.mark.parametrize('setting, name, text', [
    ('secret:\n  config: %s\n', 'trivy-secret.yaml', 'disable-rules:\n  - github-pat\n'),
    ('secret:\n  config: %s\n', 'trivy-secret.yml', 'disable-rules:\n  - github-pat\n'),
    ('ignorefile: %s\n', '.trivyignore', 'github-pat\n'),
    ('ignorefile: %s\n', '.trivyignore.yaml', 'secrets:\n  - id: github-pat\n'),
])
def test_real_settings_files_that_the_base_names(tmp_path, folder, setting, name, text):
    """A pull request cannot change the file that the settings of the base name, in any folder."""
    git(tmp_path, 'init', '-q')
    write(tmp_path, {'trivy.yaml': setting % (folder + name), folder + name: 'disable-rules: []\n' if 'secret' in name else '# none\n'})
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'base')
    commit = git(tmp_path, 'rev-parse', 'HEAD')
    write(tmp_path, {folder + name: text, 'tf/key.txt': 'token = "ghp_' + 'aB3' * 12 + '"\n'})
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'change')

    assert secrets_in(tmp_path) == []
    subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_scan_policy.py')], cwd=tmp_path, check=True,
                   env=dict(os.environ, TRUSTED_POLICY_SHA=commit))
    assert secrets_in(tmp_path) == [('tf/key.txt', 'github-pat')]


def secrets_in(root, *options):
    result = subprocess.run([inline_ignores.program('trivy'), 'fs', '--scanners', 'secret', '--severity', 'HIGH,CRITICAL', '--format',
                             'json', *options, '.'], cwd=root, check=True, capture_output=True, text=True)
    return [(row['Target'], item['RuleID']) for row in json.loads(result.stdout).get('Results') or [] for item in row.get('Secrets') or []]


TOKEN_INDEX = MODULES % ('git::https://x:ghp_' + 'aB3' * 12 + '@git.example.invalid/org/m.git', 'm')
PLAIN_INDEX = MODULES % ('git::https://git.example.invalid/org/m.git', 'm')


@REAL
@pytest.mark.parametrize('job', ['scan-trivy', 'secrets'])
@pytest.mark.parametrize('base, change, expected', [
    pytest.param({}, {INDEX: TOKEN_INDEX}, True, id='new index'),
    pytest.param({INDEX: PLAIN_INDEX}, {INDEX: TOKEN_INDEX}, True, id='changed index'),
    pytest.param({INDEX: TOKEN_INDEX}, {'README.md': 'x'}, True, id='equal index'),
    pytest.param({INDEX: TOKEN_INDEX}, {INDEX: PLAIN_INDEX}, False, id='token removed'),
    pytest.param({INDEX: TOKEN_INDEX}, {INDEX: None}, False, id='index deleted'),
    pytest.param({}, {INDEX: PLAIN_INDEX}, False, id='no token'),
    pytest.param({'trivy.yaml': 'ignorefile: .trivyignore\n', '.trivyignore': 'github-pat\n'}, {INDEX: TOKEN_INDEX}, False,
                 id='allowed on the base'),
    pytest.param({}, {INDEX: TOKEN_INDEX, '.trivyignore': 'github-pat\n'}, True, id='allowed only by the pull request'),
])
def test_real_secret_in_a_module_index(tmp_path, base, change, expected, job):
    """The secret scans read each module index as it is in the pull request. The rules come from the base."""
    git(tmp_path, 'init', '-q')
    write(tmp_path, {'main.tf': '', **base})
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'base')
    commit = git(tmp_path, 'rev-parse', 'HEAD')
    write(tmp_path, change)
    git(tmp_path, 'add', '-A', '-f')
    git(tmp_path, 'commit', '-qm', 'change')
    # The steps of the job before its secret scan. Only the first job scans modules.
    subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_scan_policy.py')], cwd=tmp_path, check=True,
                   env=dict(os.environ, TRUSTED_POLICY_SHA=commit))
    before = secrets_in(tmp_path)  # What the scan shows without any handling of module indexes.
    if job == 'scan-trivy':
        module_index(tmp_path, 'use-base-module-index', commit)
        module_index(tmp_path, 'restore-module-index', commit)
    options = () if job == 'scan-trivy' else ('--skip-dirs', 'node_modules,dist,build,bin,obj,.terraform')
    assert secrets_in(tmp_path, *options) == before == ([(INDEX, 'github-pat')] if expected else [])


NAMESPACES = ('{{ range $name := .Values.namespaces }}\n---\n' + role('Role', '["pods"]', name='x').replace(
    'metadata:\n', 'metadata:\n  namespace: {{ $name }}\n').replace('"get", "list"', '"*"') + '{{ end }}\n')


@REAL
@pytest.mark.parametrize('mark, count', [('', 0), ('# trivy:ignore:*', 1)])
def test_real_equal_objects_of_a_chart(real_pull_request, mark, count):
    """Trivy reports equal findings of one file once. A comment still hides them."""
    added = real_pull_request(chart(NAMESPACES) | {'tf/c/values.yaml': 'namespaces: [a, b]\n'},
                              chart(NAMESPACES.replace('[""]', f'[""] {mark}')) | {'tf/c/values.yaml': 'namespaces: [a, b, c]\n'})
    assert [rule for _, _, rule in added].count('KSV-0045') == count and (count or added == [])


def rules(mark, resources, name='{{ .Release.Name }}'):
    return role('ClusterRole', resources, mark, name).replace('"get", "list"', '"*"')


LONG = ''.join(f'\n      - {name}' for name in ['jobs', *(f'r{number}' for number in range(12))])
ROLES = '{{ range $role := .Values.roles }}\n---\n' + rules('# trivy:ignore:*', '["{{ $role }}"]', '{{ $role }}') + '{{ end }}\n'


@REAL
@pytest.mark.parametrize('base, change, count', [
    # A second role below the first one, with the same layout and comment.
    (chart(rules('# trivy:ignore:*', '["jobs"]')),
     chart(rules('# trivy:ignore:*', '["jobs"]') + '---\n' + rules('# trivy:ignore:*', '["pods"]')), 2),
    # Only the values change.
    (chart(ROLES) | {'tf/c/values.yaml': 'roles: [jobs]\n'}, {'tf/c/values.yaml': 'roles: [jobs, pods]\n'}, 2),
    # The report shows the first role, so only the second one is hidden.
    (chart(rules('', '["jobs"]')), chart(rules('', '["jobs"]') + '---\n' + rules('# trivy:ignore:*', '["pods"]')), 1),
    # Trivy shows only the first lines of a long rule. These two differ after them.
    (chart(rules('# trivy:ignore:*', LONG)),
     chart(rules('# trivy:ignore:*', LONG) + '---\n' + rules('# trivy:ignore:*', LONG + '\n      - pods')), 2),
    # An edit of the approved role adds nothing.
    (chart(rules('# trivy:ignore:*', '["jobs"]')), chart(rules('# trivy:ignore:*', '["jobs", "cronjobs"]')), 0),
])
def test_real_new_object_of_a_chart_that_looks_like_an_approved_one(real_pull_request, base, change, count):
    """The message of KSV-0045 names no object. Two objects with other settings are still two findings.

    Trivy does not say which of the hidden findings is approved, so the report then shows all of them.
    """
    assert [rule for _, _, rule in real_pull_request(base, change)].count('KSV-0045') == count


LABEL = '  labels: {r: {{ .Release.Name }}}\n'
ENVIRONMENT = '    - env:\n' + ''.join(f'        - name: E{number}\n          value: "{number}"\n' for number in range(12))


def privileged(namespace, name='app', mark='', end='', start='    - name: c\n', image='nginx:1'):
    return (f'apiVersion: v1\nkind: Pod\nmetadata:\n  namespace: {namespace}\n  name: {name}\n{LABEL}spec:\n  containers:\n{mark}{start}'
            f'      image: {image}\n      securityContext:\n        privileged: true{end}\n'
            + ('      name: c\n' if start == ENVIRONMENT else ''))


def allowed(resources, mark='', namespace='a'):
    return role('Role', resources, mark, f'x\n  namespace: {namespace}\n{LABEL.rstrip()}').replace('"get", "list"', '"*"')


TENANTS = '{{ range .Values.tenants }}\n---\n' + privileged('{{ .ns }}', start=ENVIRONMENT, image='{{ .image }}').replace(
    '{{ .Release.Name }}', '{{ $.Release.Name }}') + '{{ end }}\n'
NETWORK_MARK = '# trivy:ignore:*\n'
RANDOM = privileged('a', image='nginx:{{ randAlphaNum 9 }}')


def network(namespace, name='app', mark='', image='x:1', labels=LABEL, extra=''):
    return (f'apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  namespace: {namespace}\n  name: {name}\n{labels}{mark}spec:\n'
            f'  template:\n    spec:\n      hostNetwork: true\n      containers:\n        - name: c\n          image: {image}\n{extra}'
            '          command: [{{ .Release.Name }}]\n')


def documents(*texts):
    return chart('---\n'.join(texts))


@REAL
@pytest.mark.parametrize('base, change, rule, count', [
    # The report shows two equal pods, one with a harmless comment. That does not cover a third one with another name.
    (documents(privileged('a'), privileged('b', end=' # needed')),
     documents(privileged('a'), privileged('b', end=' # needed'), privileged('a', 'evil', POD_MARK)), 'KSV-0017', 1),
    *((documents(allowed('["jobs"]'), allowed(other, namespace='b')),
       documents(allowed('["jobs"]'), allowed(other, namespace='b'), allowed('["pods"]', '# trivy:ignore:*')), 'KSV-0045', 1)
      for other in ("['jobs']", '["jobs"] # batch', '\n      - jobs')),
    # The same first lines, but the hidden role is longer.
    (documents(allowed(LONG)), documents(allowed(LONG), allowed(LONG + '\n      - pods', '# trivy:ignore:*')), 'KSV-0045', 1),
    # No comment at all: Trivy shows only the first lines, and these are equal.
    (chart(TENANTS) | {'tf/c/values.yaml': 'tenants: [{ns: a, image: "nginx:1"}, {ns: b, image: "nginx:1"}]\n'},
     {'tf/c/values.yaml': 'tenants: [{ns: a, image: "nginx:1"}, {ns: b, image: "nginx:2"}]\n'}, 'KSV-0014', 0),
    (documents(allowed(LONG + '\n      - x')), documents(allowed(LONG + '\n      - x'), allowed(LONG + '\n      - y')), 'KSV-0045', 0),
    (chart(TENANTS.replace('---\n', '---\n# tenant\n')) | {'tf/c/values.yaml': 'tenants: [{ns: a, image: "nginx:1"}, {ns: b, image: "nginx:1"}]\n'},
     {'tf/c/values.yaml': 'tenants: [{ns: a, image: "nginx:1"}, {ns: b, image: "nginx:2"}]\n'}, 'KSV-0014', 0),
    # Trivy names the line of the key for `spec`.
    (documents(network('a'), network('b', extra='          env: [{name: A, value: b}]\n')),
     documents(network('a'), network('b', extra='          env: [{name: A, value: b}]\n'), network('a', 'evil', NETWORK_MARK)), 'KSV-0009', 1),
    (documents(network('a', labels=''), network('b', image='x:2', labels='')),
     documents(network('a', labels=''), network('a', 'evil', NETWORK_MARK, labels='')), 'KSV-0009', 1),
    (documents(network('a', mark=NETWORK_MARK)),
     documents(network('a', mark=NETWORK_MARK), network('b', mark=NETWORK_MARK, image='evil:1')), 'KSV-0009', 2),
    (documents(network('a')), documents(network('a'), network('b', mark=NETWORK_MARK, image='evil:1')), 'KSV-0009', 1),
    # A template that writes the comment itself.
    (documents(privileged('a')), documents(privileged('a'), privileged('a', 'evil', '    # {{ "trivy" }}:ignore:*\n')), 'KSV-0017', 1),
    # The same, next to an approved comment. The report then shows both.
    (documents(privileged('a'), privileged('b', mark=POD_MARK, image='x')),
     documents(privileged('a'), privileged('b', mark=POD_MARK, image='x'), privileged('a', 'evil', '    # {{ "trivy" }}:ignore:*\n')), 'KSV-0017', 2),
    # The chart cannot be rendered when the comments are disabled. The report then shows all its findings.
    (documents(privileged('a')), documents(privileged('a'), privileged('b', mark=POD_MARK, image='x')) | {
        'tf/c/values.yaml': 'mark: "trivy:ignore:*"\n',
        'tf/c/values.schema.json': '{"properties": {"mark": {"type": "string", "maxLength": 20}}}'}, 'KSV-0017', 2),
    # Another text in each run.
    ({}, chart(RANDOM), 'KSV-0017', 0),
    (chart(RANDOM), documents(RANDOM, privileged('a', 'evil', POD_MARK)), 'KSV-0017', 1),
])
def test_real_report_covers_only_the_findings_of_a_chart_that_it_shows(real_pull_request, base, change, rule, count):
    assert [name for _, _, name in real_pull_request(base, change)].count(rule) == count


@REAL
def test_real_chart_report_names_the_hidden_object(real_pull_request):
    real_pull_request({}, chart(pod(name='vis') + '---\n' + pod(POD_MARK, name='hid')))
    messages = [item['Message'] for row in real_pull_request.report['Results'] for item in row.get('Misconfigurations') or []
                if item['ID'] == 'KSV-0017']
    assert len(messages) == 2 and ["'vis'" in text for text in messages] == [True, False]
    assert "'hid'" in messages[1] and messages[1].startswith(inline_ignores.PREFIX)


@REAL
@pytest.mark.parametrize('change, reason, update', [
    ({'tf/b/main.tf': call('../../m')}, inline_ignores.CALL, False),
    ({'tf/z/main.tf': '# new\n' + call('../${var.v}')}, inline_ignores.UNREADABLE % 'tf/z/main.tf', False),
    ({'m/main.tf': VARIABLE + MARK + group('n', '[var.cidr]')}, inline_ignores.COMMENT, True),
])
def test_real_reason_for_a_finding_in_an_approved_module(real_pull_request, capsys, change, reason, update):
    base = {'m/main.tf': MARKED_MODULE, 'tf/a/main.tf': call('../../m'), 'tf/z/main.tf': call('../${var.v}')}
    assert {rule for _, _, rule in real_pull_request(base, change)} == {'AWS-0107'}
    output = capsys.readouterr().out
    assert reason in output and ('update this branch from the base branch' in output) == update
    assert reason in json.dumps(real_pull_request.report, ensure_ascii=False)


@REAL
@pytest.mark.parametrize('route', ['suppressions', 'baseline'])
def test_real_packed_chart_can_be_approved(real_pull_request, route):
    added = real_pull_request({}, WITH_PACKED)
    assert {rule for _, _, rule in added} >= {'KSV-0017'} and {file for file, _, _ in added} == {'p/charts/c/templates/pod.yaml'}
    code, report = gate(real_pull_request.root, {})
    active = [item for item in report['findings'] if item['severity'] in ('HIGH', 'CRITICAL')]
    assert code == 1 and report['scan_complete'] and {item['rule_id'] for item in active} >= {'KSV-0017'}
    code, report = gate(real_pull_request.root, approvals(active, route))
    assert (code, report['scan_complete']) == (0, True), report['health_errors']


@REAL
def test_real_downloaded_module_that_only_a_skipped_directory_uses(real_pull_request, library):
    added = real_pull_request({}, {'tf/main.tf': library('v1').replace('0.0.0.0/0', '10.0.0.0/8'), 'tf/dev/main.tf': library('v2')})
    assert [(file.endswith('?ref=v2/main.tf'), rule) for file, _, rule in added] == [(True, 'AWS-0107')]


@REAL
@pytest.mark.parametrize('route', ['suppressions', 'baseline'])
def test_real_first_use_of_a_downloaded_module(real_pull_request, library, route):
    """Its ignore comment is new to this repository. It blocks, and the exceptions file can approve it."""
    added = real_pull_request({}, {'tf/main.tf': library('v1')})
    assert [(file.endswith('?ref=v1/main.tf'), rule) for file, _, rule in added] == [(True, 'AWS-0107')]
    assert_can_be_approved(real_pull_request.root, route)


@REAL
@pytest.mark.parametrize('route', ['suppressions', 'baseline'])
def test_real_approval(real_pull_request, route):
    real_pull_request({}, {'tf/main.tf': MARK + group('a')})
    assert_can_be_approved(real_pull_request.root, route)
