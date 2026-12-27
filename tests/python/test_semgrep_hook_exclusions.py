"""Files a consumer excludes from the Semgrep hooks are named, and only they are left out (issue 188)."""
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

import jsonschema
import pytest
import yaml

from .tool_helpers import application

ROOT = Path(__file__).resolve().parents[2]
CLEAN = {'results': [], 'errors': []}
FINDING = {'check_id': 'planted', 'path': 'x', 'start': {'line': 1},
           'extra': {'severity': 'ERROR', 'message': 'fixture'}}
HOOKS = [('semgrep-csharp', 'csharp', 'cs'), ('semgrep-typescript', 'typescript', 'ts')]


@pytest.fixture(params=['sh', 'ps1'])
def run(request, tmp_path):
    """Commit-stage run of a real hook with a recording scanner; returns (result, output, scanned)."""
    shell = request.param
    executable = shutil.which('bash' if shell == 'sh' else 'pwsh')
    if not executable:
        pytest.skip('Shell unavailable')
    consumer = tmp_path / 'consumer'
    consumer.mkdir()
    subprocess.run(['git', 'init', '-q', str(consumer)], check=True)

    def invoke(hook, files, config=None, report=CLEAN):
        for name in files:
            path = consumer / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('x\n', encoding='utf-8')
        if config is not None:
            text = config if isinstance(config, str) else yaml.safe_dump(config)
            (consumer / 'scan-config.yaml').write_text(text, encoding='utf-8')
        subprocess.run(['git', '-C', str(consumer), 'add', '-A'], check=True)
        seen = tmp_path / 'seen.json'
        application(tmp_path / 'tools', 'semgrep',
                    'import json, pathlib, sys\n'
                    'args = sys.argv[1:]\n'
                    f'pathlib.Path({str(seen)!r}).write_text(json.dumps(args[args.index("--") + 1:]))\n'
                    f'pathlib.Path(args[args.index("--output") + 1]).write_text({json.dumps(report)!r})\n')
        env = dict(os.environ, SCAN_HOOK_ID=hook,
                   PATH=str(tmp_path / 'tools') + os.pathsep + os.environ['PATH'])
        for name in ('SCAN_ALLOW_TOOL_ERRORS', 'SCAN_CONFIG_FILE'):
            env.pop(name, None)
        command = [executable] if shell == 'sh' else [executable, '-NoProfile', '-File']
        result = subprocess.run([*command, str(ROOT / f'hooks/{hook}.{shell}')], cwd=consumer, env=env,
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        scanned = sorted(json.loads(seen.read_text())) if seen.exists() else None
        return result, result.stdout + result.stderr, scanned
    return invoke


def exclude(language, *patterns):
    return {'schema_version': '1.0', 'languages': {language: {'enabled': True, 'semgrep_hook_exclude': list(patterns)}}}


@pytest.mark.parametrize('hook,language,extension', HOOKS)
def test_excluded_files_are_named_and_near_matches_are_scanned(run, hook, language, extension):
    excluded = [f'Data/Migrations/Init.Designer.{extension}', f'My App/Migrations/Add Users.Designer.{extension}']
    kept = [f'App.{extension}', f'Data/Migrations/Init.{extension}', f'Data/Migrations/InitDesigner.{extension}',
            f'Data/Migrations/Old/Init.Designer.{extension}', f'Data/MyMigrations/Init.Designer.{extension}',
            f'My App/Add Users.{extension}', f'Extra/migrations/Init.Designer.{extension}']
    # Names that differ only in letter case are one file on Windows and macOS.
    assert len({name.casefold() for name in excluded + kept}) == len(excluded + kept)
    result, output, scanned = run(hook, excluded + kept, exclude(language, f'**/Migrations/*.Designer.{extension}'))
    assert result.returncode == 0, output
    assert scanned == sorted(kept)
    for name in excluded:
        assert f'NOT SCANNED: {name} (excluded by languages.{language}.semgrep_hook_exclude)' in output
    assert output.count('NOT SCANNED') == len(excluded)
    assert 'PASS: No findings' in output and '2 staged file(s) excluded, not scanned' in output


@pytest.mark.parametrize('hook,language,extension', HOOKS)
def test_a_run_with_every_file_excluded_is_not_called_a_pass(run, hook, language, extension):
    result, output, scanned = run(hook, [f'gen/a b.{extension}'], exclude(language, 'gen/**'))
    assert (result.returncode, scanned) == (0, None), output
    assert f'NOT SCANNED: gen/a b.{extension} ' in output
    assert 'nothing was scanned' in output and 'PASS' not in output


def test_a_control_character_in_an_excluded_name_is_replaced_and_other_letters_are_kept(run):
    names = ['gen/a\u0085b\u009bc.cs', 'gen/\u00c0\u00e9\u4e00.cs']
    result, output, scanned = run('semgrep-csharp', names, exclude('csharp', 'gen/**'))
    assert (result.returncode, scanned) == (0, None), output
    assert 'NOT SCANNED: gen/a?b?c.cs ' in output
    assert '\u0085' not in output and '\u009b' not in output
    if 'pwsh' not in str(result.args[0]).lower():  # pwsh writes the console code page on Windows
        assert f'NOT SCANNED: {names[1]} ' in output


def test_a_finding_beside_an_excluded_file_blocks(run):
    result, output, scanned = run('semgrep-csharp', ['gen/a.cs', 'b.cs'], exclude('csharp', 'gen/*'),
                                  {'results': [FINDING], 'errors': []})
    assert (result.returncode, scanned) == (1, ['b.cs']), output
    assert 'NOT SCANNED: gen/a.cs ' in output and 'FAIL:' in output


@pytest.mark.parametrize('config', [
    None,
    exclude('typescript', '**'),
    exclude('csharp'),
    # A key earlier releases generated and ignored must not start excluding files.
    {'languages': {'csharp': {'enabled': True, 'exclude_patterns': ['**']}}, 'global': {'exclude_paths': ['**']}},
    # The hooks never read this file's other problems, so they still do not matter here.
    'languages: [unclosed\n',
], ids=['no-config', 'other-language', 'empty-list', 'ignored-keys', 'unrelated-bad-config'])
def test_without_an_exclusion_every_file_is_scanned(run, config):
    result, output, scanned = run('semgrep-csharp', ['a.cs', 'gen/b c.cs'], config)
    assert (result.returncode, scanned) == (0, ['a.cs', 'gen/b c.cs']), output
    assert 'NOT SCANNED' not in output and 'excluded' not in output


def test_semgrepignore_alone_still_excludes_nothing(run):
    """Consumers already have this file; it must not start removing files from the hooks."""
    result, output, scanned = run('semgrep-csharp', ['.semgrepignore', 'x/a.cs'])
    assert (result.returncode, scanned) == (0, ['x/a.cs']), output


@pytest.mark.parametrize('value', ['**/*.cs', ['!a.cs'], ['gen/'], [5], None], ids=str)
def test_an_unusable_exclusion_blocks_before_the_scan(run, value):
    config = {'languages': {'csharp': {'enabled': True, 'semgrep_hook_exclude': value}}}
    result, output, scanned = run('semgrep-csharp', ['a.cs'], config)
    assert (result.returncode, scanned) == (1, None), output
    assert 'languages.csharp.semgrep_hook_exclude' in output and 'PASS' not in output


@pytest.mark.parametrize('pattern', ['*a*a*a*a.g.cs', 'gen/*a*a*a*a*/x.cs'])
def test_too_many_wildcards_in_one_name_block_and_name_the_pattern(run, pattern):
    result, output, scanned = run('semgrep-csharp', ['a.cs'], exclude('csharp', 'gen/**', pattern))
    assert (result.returncode, scanned) == (1, None), output
    assert f"at most 3 '*' in one name, pattern {pattern!r}" in output
    assert 'PASS' not in output and 'NOT SCANNED' not in output


@pytest.mark.parametrize('pattern,name,status,selected', [
    # Each of these backtracks for longer than the time limit without its rule.
    ('*a' * 8 + '.g.cs', 'a' * 120, 1, ''),
    ('*a*a*a/' * 4 + 'x.cs', ('a' * 40 + '/') * 4 + 'a.cs', 0, ''),
    ('**/' * 30 + 'x.cs', 'd/' * 24 + 'a.cs', 0, ''),
    ('**/' * 30 + 'a.cs', 'd/' * 24 + 'a.cs', 0, '0'),
    ('d/' + '**/' * 29 + '**', 'd/' * 24 + 'a.cs', 0, '0'),
    ('**/d/' * 20 + 'x.cs', 'd/' * 40 + 'a.cs', 0, ''),
    ('**/d/' * 20 + 'a.cs', 'd/' * 40 + 'a.cs', 0, '0'),
], ids=['stars', 'stars-in-several-names', 'directories-miss', 'directories-match', 'directories-at-the-end',
        'names-between-miss', 'names-between-match'])
def test_a_slow_pattern_ends_in_time(tmp_path, pattern, name, status, selected):
    config = tmp_path / 'scan-config.yaml'
    config.write_text(yaml.safe_dump(exclude('csharp', pattern)), encoding='utf-8')
    listing = tmp_path / 'listing'
    listing.write_bytes(name.encode() + b'\0')
    result = subprocess.run([sys.executable, str(ROOT / 'hooks/lib/semgrep_exclude.py'), 'csharp', str(config),
                             str(listing)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout.strip()) == (status, selected), result.stderr


@pytest.mark.parametrize('pattern,matches,misses', [
    ('a.cs', ['a.cs'], ['x/a.cs', 'a.cs2', 'aXcs', 'A.cs']),
    ('**/a.cs', ['a.cs', 'x/a.cs', 'x/y/a.cs'], ['xa.cs', 'a.cs/b.cs']),
    ('gen/*', ['gen/a.cs', 'gen/.a b.cs'], ['gen/x/a.cs', 'x/gen/a.cs', 'gen2/a.cs']),
    ('gen/**', ['gen/a.cs', 'gen/x/a.cs'], ['gen.cs', 'x/gen/a.cs']),
    ('gen', [], ['gen/a.cs']),
    ('x/**/a.cs', ['x/a.cs', 'x/y/z/a.cs'], ['x/ya.cs', 'xa.cs']),
    ('app/[id]/*.g.ts', ['app/[id]/p.g.ts'], ['app/i/p.g.ts', 'app/[id]/pXg.ts']),
    ('*ModelSnapshot.cs', ['AppModelSnapshot.cs'], ['d/AppModelSnapshot.cs', 'AppModelSnapshots.cs']),
])
def test_pattern_rules(pattern, matches, misses):
    module = runpy.run_path(str(ROOT / 'hooks/lib/semgrep_exclude.py'))
    fits = module['compile_pattern'](pattern)
    assert [name for name in matches + misses if fits(name)] == matches


@pytest.mark.parametrize('pattern,accepted', [
    *((good, True) for good in ('a.cs', '**', '**/a b/*.cs', 'a/**/b*c*.cs', '.hidden/*', '..a/b', '[id]/a.ts',
                                '*a*b*.cs', '**/*a*b*/*c*d*')),
    *((bad, False) for bad in ('', '!a', '/a', 'a/', 'a//b', './a', '../a', 'a/..', 'a/./b', 'a**', '**a/b', '***',
                               'a\\b', '*a*b*c*.cs', 'x/*a*b*c*d', '**/*.*.*.*/a.cs')),
])
def test_hook_and_schema_accept_the_same_patterns(pattern, accepted):
    regex = runpy.run_path(str(ROOT / 'hooks/lib/scan_config.py'))['EXCLUDE_PATTERN']
    schema = json.loads((ROOT / 'schemas/scan-config.schema.json').read_text(encoding='utf-8'))
    items = schema['$defs']['language']['properties']['semgrep_hook_exclude']['items']
    assert items['pattern'] == regex
    assert bool(re.fullmatch(regex, pattern)) is accepted
    assert jsonschema.Draft202012Validator(schema).is_valid(exclude('csharp', pattern)) is accepted
