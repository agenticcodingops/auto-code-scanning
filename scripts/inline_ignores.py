"""Report findings that a pull request hides from Trivy or TFLint in the hosted scan.

Trivy and TFLint honour ignore comments in the scanned source and have no option that turns them off,
and Trivy leaves out some directories without a message. So a pull request could remove a finding from
its own check. This step runs after the normal scan. It finds what the source hides, compares it with
the trusted base commit, and adds to the scanner report each finding that the base does not already hide.

What counts as hidden:
- Terraform and CloudFormation: each finding that the log of the normal scan names as ignored. A second scan,
  with the ignore comments disabled, gives the details. A logged finding that it does not show is reported as HIGH.
- Helm charts: Trivy logs nothing there. The rendered objects are scanned again without the text around them.
- Dockerfiles: each rule passes or fails. A rule that does neither was ignored.
- The report of the normal scan must hold everything that a scan of the commit shows.

Known limits: code that looks safe to a scanner without any ignore comment is not found. An approved ignore
inside a shared module is bound to the calls of the module, not to their arguments. Trivy does not follow
symbolic links.
"""
from collections import Counter, defaultdict, namedtuple
import fnmatch
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # Python runs isolated and does not add this folder.
from prepare_scan_policy import POLICY_NAMES  # noqa: E402
from safe_io import write_text  # noqa: E402
from scan_policy import hcl_tokens, scanner_path  # noqa: E402

TRIVY_MARKER = re.compile(rb'(trivy|tfsec):(?=[^ \n]*ignore)')
TFLINT_MARKER = re.compile(rb'tflint-(?=ignore)')
# Matches every escape, so that an escaped backslash is never the start of the next one.
JSON_ESCAPE = re.compile(rb'\\(?:u00([2-7][0-9a-fA-F])|.)', re.DOTALL)
# No source can contain the text that takes the place of a comment, because it is new in each run.
RUN = secrets.token_hex(4)
HCL_FILES = ('.tf', '.tofu')
# Skipped at the top of the scanned directory: the first three by Trivy itself, the others by the workflow.
SKIPPED_DIRECTORIES = ('dev', 'proc', 'sys', 'node_modules', '.terraform')
GATE_SKIP_DIRS = '.terraform,node_modules,.git'
# Written by `terraform init`. Trivy takes a module from the folder that it names, and not from the module's source.
MODULE_INDEX = '.terraform/modules/modules.json'
ALL_SEVERITIES = 'UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL'
TRIVY_LOG = re.compile(r'Ignore finding\s+rule=("(?:\\.|[^"\\])*"|\S+)\s+range=("(?:\\.|[^"\\])*"|\S+)\s*$')
TFLINT_LOG = re.compile(r'\[INFO\] (.+?):(\d+),\d+-(?:(\d+),)?\d+ \(([\w-]+)\) is ignored by tflint-ignore')
SCAN_STARTED = 'Misconfiguration scanning is enabled'
NOT_LOADED = re.compile(r'Failed to load module\b.*?\bloc=("(?:\\.|[^"\\])*"|\S+)')
PREFIX = 'Hidden from the normal scan: '
COMMENT = 'an inline ignore comment that is not approved on the base branch hides this finding.'
CALL = ('an ignore comment in a module hides this finding. The base branch has the comment, but not each call that leads to it. '
        'Fix the finding, or approve it on the base branch.')
UNREADABLE = ('an ignore comment in a module hides this finding. The approvals in modules do not count, because these changed '
              'files cannot be read or have a module source that is not a plain text: %s.')
SKIPPED = "it is new in this pull request, in or behind a folder that Trivy's normal scan leaves out."
CHANGED = 'the normal scan did not read this file as it is in the commit.'
INDEX = 'the normal scan uses the .terraform/modules/modules.json of the base branch. With the one of this pull request, this shows.'
GUIDE = 'https://github.com/agenticcodingops/auto-code-scanning/blob/main/docs/SUPPRESSION-GOVERNANCE.md#inline-ignore-comments'

# The findings, the ignored findings of the log, the number of results for each Dockerfile and rule, what the charts hold,
# the charts' part of the report, and the files with a module call that did not load.
Scan = namedtuple('Scan', 'findings ignored results charts rows unloaded', defaults=((), {}, (), (), ()))


def program(name):
    return shutil.which(name) or name


def git(root, *arguments, **options):
    return subprocess.run(['git', '-C', str(root), *arguments], check=True, capture_output=True, **options).stdout


def names_in(root, commit):
    return [os.fsdecode(name) for name in git(root, 'ls-tree', '-r', '-z', '--name-only', commit).split(b'\0') if name]


def export_commit(root, commit, target):
    """Write a commit's files without touching the checkout or its index, and without reading the checkout."""
    target.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        empty = Path(folder) / 'empty'
        empty.mkdir()
        # Attributes come from this commit, not from the checkout. LFS files stay pointers, as in the job's checkout.
        environment = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / 'index'), GIT_LFS_SKIP_SMUDGE='1')
        git(root, 'read-tree', commit, env=environment)
        git(root, f'--work-tree={empty}', 'checkout-index', '--all', '--force', f'--prefix={target.as_posix()}/',
            env=environment)
    use_module_indexes(root, commit, target)


def export_source(root, trusted, target):
    """Write the scanned commit with the scanner policy files that the job restored from the base.

    A policy file can also be a template that Trivy reads. When the job replaced it, write the version of the commit
    beside it. Return the real name of each such copy. Below the root, these scans use no policy file, so any file
    there is the one of the commit. The module indexes are those of the base.
    """
    export_commit(root, 'HEAD', target)
    use_module_indexes(root, trusted, target)
    copies, proposed = {}, set(names_in(root, 'HEAD'))
    for name in {*proposed, *names_in(root, trusted)}:
        if name in POLICY_NAMES:
            source, destination = Path(root) / name, target / name
            data = destination.read_bytes() if name in proposed and not destination.is_symlink() else None
            destination.unlink(missing_ok=True)
            if source.is_file() and not source.is_symlink():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
                data = None if data == destination.read_bytes() else data
            if data is not None and destination.suffix in ('.yaml', '.yml'):
                copy = destination.with_name(f'{destination.stem}-{RUN}{destination.suffix}')
                copy.write_bytes(data)
                copies[copy.relative_to(target).as_posix()] = name
    return copies


def module_indexes(root, commit):
    """Map the name of each module index in a commit to its mode and object."""
    entries = [entry.split(b'\t', 1) for entry in git(root, 'ls-tree', '-r', '-z', commit).split(b'\0') if entry]
    return {os.fsdecode(name): kind for kind, name in entries if f'/{os.fsdecode(name)}'.endswith(f'/{MODULE_INDEX}')}


def use_module_indexes(root, trusted, tree, commit=None):
    """Give a tree the module indexes of the trusted commit, or of the named one, and no links in .terraform folders.

    Such a link could lead to another index.
    """
    def behind_a_link(path):
        return any(parent.is_symlink() for parent in path.parents if parent != tree and parent.is_relative_to(tree))
    commit = commit or trusted
    for name in sorted({*names_in(root, 'HEAD'), *names_in(root, trusted)}):
        path = tree / name
        if '.terraform' in name.split('/') and not behind_a_link(path) and (
                path.is_symlink() or f'/{name}'.endswith(f'/{MODULE_INDEX}') and path.is_file()):
            path.unlink()
    for name, kind in module_indexes(root, commit).items():
        path = tree / name
        if kind.startswith(b'100') and not behind_a_link(path) and not path.is_dir() and not any(
                parent.is_file() for parent in path.parents):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git(root, 'show', f'{commit}:{name}'))


def changed_module_indexes(root, trusted, directory):
    """Map each module index in the scanned directory that the commit changes to whether the commit still has it."""
    old, new = module_indexes(root, trusted), module_indexes(root, 'HEAD')
    return {name: name in new for name in {*old, *new}
            if old.get(name) != new.get(name) and (directory == '.' or name.startswith(f'{directory}/'))}


def not_loaded(scan, normal, indexes, directory):
    """List the files with a call of a module that neither scan loaded, where one of these module indexes applies."""
    folders = [posixpath.relpath(name[:-len(MODULE_INDEX)] or '.', directory) for name in indexes]
    # A call inside a module of the index has the address of the module in front of its folder.
    return sorted({name for name in scan.unloaded for folder in folders
                   if (posixpath.dirname(name) or '.') == folder and name in normal.unloaded
                   or f'/{posixpath.normpath(f"{folder}/.terraform")}/' in f'/{name}'})


def restored_template(workspace, tree, directory, file):
    name = posixpath.normpath(posixpath.join(directory, file))
    return '/' in name and posixpath.basename(name) in POLICY_NAMES and read(workspace, name) != read(tree, name)


def disable_markers(root, pattern):
    """Disable ignore comments in place. Every line keeps its number."""
    for folder, _, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            if path.is_symlink() or not path.is_file():
                continue
            data = original = path.read_bytes()
            if name.endswith('.json') and pattern is TFLINT_MARKER:
                # TFLint reads the decoded JSON string.
                data = JSON_ESCAPE.sub(lambda match: match[0] if match[1] in (None, b'22', b'5c', b'5C')
                                       else bytes([int(match[1], 16)]), data)
            data = pattern.sub(lambda match: match[0].replace(b':', b'-').replace(b'tflint-', b'tflint_') + RUN.encode(), data)
            if data != original:
                path.chmod(0o644)
                path.write_bytes(data)


def original_text(record):
    """Put the comments back into a record of the second scan."""
    return json.loads(json.dumps(record).replace(f'-{RUN}', ':').replace(f'_{RUN}', '-'))


@lru_cache(maxsize=None)
def hcl_blocks(text):
    """List (first line, last line, header, statements) of each top-level block.

    A statement is (line, names, value): the names on the way to it, two levels deep, and its value if that is one token.
    Raise ValueError when the reading is not certain.
    """
    tokens = [(position, token) for position, token in hcl_tokens(text) if not token.startswith(('#', '//', '/*'))]
    blocks, header, opened, statements, names = [], [], [], [], []
    line, counted, start, fresh = 1, 0, 0, True
    for number, (position, token) in enumerate(tokens):
        line, counted = line + text.count('\n', counted, position), position
        if token in ('\n', '\r\n', ','):
            if not opened and header:
                raise ValueError('This is not a block')
            fresh = True
        elif token in ('{', '[', '('):
            if not opened and token != '{':
                raise ValueError('This is not a block')
            if not opened:
                statements, names = [], []
            elif fresh and opened in (['{'], ['{', '{']):  # A name in brackets is an expression.
                names = [*names[:len(opened) - 1], None]
                statements.append((line, tuple(names), None))
            opened.append(token)
            fresh = True
        elif token in ('}', ']', ')'):
            if not opened or opened.pop() + token not in ('{}', '[]', '()'):
                raise ValueError('The brackets do not match')
            if not opened:
                blocks.append((start, line, header, statements))
                header = []
            fresh = False
        else:
            if not opened:
                start = start if header else line
                header = [*header, token]
            elif fresh and opened in (['{'], ['{', '{']):
                names = [*names[:len(opened) - 1], token if re.match(r'[\w"]', token) else None]
                after = [item for _, item in tokens[number + 1:number + 4]]
                single = len(after) == 3 and after[0] == '=' and after[2] in ('\n', '\r\n', '}')
                statements.append((line, tuple(names), after[1] if single else None))
            fresh = False
    if opened or header:
        raise ValueError('A block is not closed')
    return blocks


def definition_at(text, line):
    """Name the definition around a line: '' outside any block, None when it is not certain."""
    try:
        blocks = hcl_blocks(text)
    except ValueError:
        return None
    found = [block for block in blocks if block[0] <= line <= block[1]]
    if len(found) != 1:
        return None if found else ''
    _, _, header, statements = found[0]
    if header in (['locals'], ['terraform']):
        # These blocks have no name, and a file can hold several. The name of the statement identifies the line.
        near = max((number for number, _, _ in statements if number <= line), default=None)
        names = [names for number, names, _ in statements if number == near]
        if names:
            return None if None in names[0] else ' '.join([*header, *names[0]])
    return ' '.join(header) if sum(block[2] == header for block in blocks) == 1 else None


def read(folder, name):
    try:
        return (folder / name).read_bytes()
    except (OSError, ValueError):
        return None


def without_version(name, folder):
    """Trivy names a file of a downloaded module by its source address, and a version in it can contain slashes."""
    if '?' not in name or (folder / name).is_file():
        return name
    return f"{name.split('?')[0]}/{posixpath.basename(name)}"


def module_sources(path):
    """Yield (name, source) of each module call in a Terraform file. The source is None when it is not a plain text."""
    text = path.read_bytes().decode('utf-8')
    if path.suffix == '.json':
        parts = json.loads(text)
        for part in parts if isinstance(parts, list) else [parts]:
            calls = part.get('module', {})
            for entry in calls if isinstance(calls, list) else [calls]:
                for name, bodies in entry.items():
                    for body in bodies if isinstance(bodies, list) else [bodies]:
                        yield name, body.get('source')
        return
    for _, _, header, statements in hcl_blocks(text):
        if header[0] == 'module' and len(header) == 2:
            values = [value for _, names, value in statements if names == ('source',)]
            yield header[1].strip('"'), json.loads(values[0]) if len(values) == 1 and values[0] else None


def module_calls(tree, other):
    """Return the module calls of a tree as (folder, name, target), and the files that cannot be read.

    A file that cannot be read makes no difference when the other tree holds the same file.
    """
    calls, unreadable = set(), []
    for path in sorted(tree.rglob('*')):
        if not path.name.endswith((*HCL_FILES, *(f'{suffix}.json' for suffix in HCL_FILES))) or not path.is_file():
            continue
        name = path.relative_to(tree).as_posix()
        folder = posixpath.dirname(name)
        try:
            for call, source in module_sources(path):
                if not isinstance(source, str) or '${' in source or '%{' in source:
                    raise ValueError('The source of a module is not a plain text')
                local = source.startswith(('./', '../'))
                calls.add((folder, call, posixpath.normpath(posixpath.join(folder, source)) if local else source.split('?')[0]))
        except (ValueError, AttributeError, TypeError):
            if read(tree, name) != read(other, name):
                unreadable.append(name)
    return calls, unreadable


def calls_of(finding, calls, directory):
    """Return every call that leads to the module of a finding, also through other modules."""
    folder = posixpath.normpath(posixpath.join(directory, posixpath.dirname(finding.file)))
    steps = {(posixpath.normpath(posixpath.join(directory, posixpath.dirname(file))), name) for name, file in finding.calls}
    targets, found = {folder}, set()
    targets.update(target for place, name, target in calls if (posixpath.normpath(place or '.'), name) in steps)
    while True:
        more = {call for call in calls if call[2] in targets} - found
        if not more:
            return found
        found |= more
        targets |= {posixpath.normpath(call[0] or '.') for call in more}


class Finding:
    """One finding: where it is, which definition it belongs to, and the scanner's own record of it."""

    def __init__(self, rule, file, start, end, owner='', detail='', record=None, per_file=False, callers=(), calls=()):
        self.rule, self.file, self.start, self.end = rule, file, start, end
        self.owner, self.detail, self.record = owner, detail, record
        self.per_file = per_file  # The scanner names no definition: count the findings in the file.
        self.callers = callers  # The files with the definitions that lead here.
        self.calls = calls  # The module calls among them: (name, file).
        self.certain = True  # False: the second scan did not show everything in this file.
        self.reason = COMMENT

    @property
    def place(self):
        return self.rule, self.file, self.start, self.end

    @property
    def definition(self):
        return *self.place, self.owner

    @property
    def occurrence(self):
        return *self.definition, self.detail


def subtract(findings, others, key='occurrence'):
    """Multiset difference: two instances of one resource are two findings."""
    remaining, result = Counter(getattr(item, key) for item in others), []
    for item in findings:
        if remaining[getattr(item, key)]:
            remaining[getattr(item, key)] -= 1
        else:
            result.append(item)
    return result


def ignored_findings(scanner, honoured, disabled):
    """List what ignore comments hide: the difference between two scans, checked against the log of the first one."""
    hidden = subtract(disabled.findings, honoured.findings)
    gained = Counter(item.place for item in disabled.findings)
    gained.subtract(Counter(item.place for item in honoured.findings))
    for item in honoured.ignored:
        # The log and the report name a rule differently.
        places = [(rule, *item.place[1:]) for rule in scanner.report_ids(item.rule)]
        match = next((place for place in places if gained[place] > 0), None)
        if match:
            gained[match] -= 1
        else:
            hidden.append(item)
    return hidden + scanner.unlogged_findings(honoured, disabled, hidden)


def hidden_findings(scanner, tree, work, wide, gate=()):
    """Scan a tree as the normal scan does. Return that scan, and the findings that the source hides from it.

    The gate is the list of ignored findings in the log of the normal scan itself. A value can differ between
    the checkout and this copy, so only that log shows what the normal scan ignored.
    """
    plain = work / 'disabled-source' / 'tree'

    def ignored(seen, output, **options):
        # Without a comment both scans are the same.
        if not seen.ignored and not scanner.unlogged_markers(tree, seen):
            return ignored_findings(scanner, seen, seen)
        if not plain.exists():
            shutil.copytree(tree, plain, symlinks=True)
            disable_markers(plain, scanner.marker)
        return ignored_findings(scanner, seen, scanner.scan(plain, work / output, plain=True, **options))

    normal = scanner.scan(tree, work / 'normal')
    normal = normal._replace(ignored=[*normal.ignored, *subtract(gate, normal.ignored, key='place')])
    hidden = ignored(normal, 'disabled')
    # More scans that also read the skipped directories. They only add what is in or behind such a directory.
    for scope in ('alone', 'all') if wide else ():
        seen = scanner.scan(tree, work / scope / 'seen', wide=scope)
        extra = subtract(seen.findings, normal.findings)
        for item in extra:
            item.reason = SKIPPED
        extra = [item for item in extra + ignored(seen, f'{scope}/disabled', wide=scope)
                 if not item.record or scanner.in_skipped_directory(tree, item)]
        hidden += subtract(extra, normal.findings + hidden)
        normal = normal._replace(unloaded=seen.unloaded)  # The normal scan does not read an index in a skipped directory.
    return normal, hidden


def identity(finding, directory, other):
    """Name a finding so that an edit elsewhere does not change it. None: no approval can cover it.

    The other directory is the same one in the other commit. In a file that is equal in both, a place needs no name.
    """
    data = read(directory, finding.file)
    unchanged = data is not None and data == read(other, finding.file)
    file = finding.file if data is not None else without_version(finding.file, directory)
    if finding.per_file:
        return (finding.rule, file, '') if finding.certain or unchanged else None
    if unchanged and not finding.owner:
        return finding.rule, file, finding.start, finding.end
    hcl = file.endswith(HCL_FILES)
    if finding.owner and (hcl or data is None or not shares_a_line(finding, file, data)):
        return finding.rule, file, finding.owner
    if data is None:
        return None
    if not hcl:
        return finding.rule, file, finding.owner, hashlib.sha256(data).hexdigest()
    try:
        address = definition_at(data.decode('utf-8'), finding.start)
    except ValueError:
        address = None
    return None if address is None else (finding.rule, file, address)


@lru_cache(maxsize=None)
def template_resources(data, is_json):
    """List (name, first line, last line) of each resource in a CloudFormation template.

    Raise an error when the reading is not certain.
    """
    import yaml  # Only the Trivy job installs it.

    class Loader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError('An alias puts one text in several places')
            return super().compose_node(parent, index)

    def entries(node):
        if not isinstance(node, yaml.MappingNode):
            raise ValueError('This is not a mapping')
        names = [key.value for key, _ in node.value]
        if not all(isinstance(name, str) for name in names) or '<<' in names or len({*names}) != len(names):
            raise ValueError('The names are not certain')
        return node.value

    text = data.decode('utf-8')
    if re.search('\r(?!\n)|[\x85\u2028\u2029]', text):
        raise ValueError('The readers count lines differently')
    # YAML includes JSON, except for the tabs between its values.
    root = yaml.compose(text.replace('\t', ' ') if is_json else text, Loader=Loader)
    found = []
    for key, value in entries(next(value for key, value in entries(root) if key.value == 'Resources')):
        start, end = value.start_mark.line + 1, value.end_mark.line + 1
        if value.flow_style is False and value.end_mark.column <= key.start_mark.column:
            end -= 1  # A block ends where the next text starts.
        # In YAML, Trivy takes the line above the first setting of a resource.
        found.append((key.value, min(key.start_mark.line + 1, start if is_json else start - 1), end))
    return found


def template_resource(path, line):
    """Name the CloudFormation resource around a line: '' when it is not certain."""
    try:
        resources = template_resources(path.read_bytes(), path.suffix == '.json')
    except ImportError:
        raise
    except Exception:  # Whatever the reason: without a name, only an unchanged file is approved.
        return ''
    names = [name for name, start, end in resources if start <= line <= end]
    return names[0] if len(names) == 1 else ''


def shares_a_line(finding, file, data):
    """In JSON or YAML one line can hold several definitions, and then the place does not name one."""
    line = data.split(b'\n')[finding.start - 1:finding.start]
    text = re.sub(r'\$\{[^{}"]*\}', '', line[0].decode('utf-8', 'replace')) if line else ''
    if finding.start != finding.end or '{' not in text:
        return False
    # A CloudFormation resource needs a type. It can also come from an escape, an alias or a merge key.
    return file.endswith(tuple(f'{suffix}.json' for suffix in HCL_FILES)) or bool(re.search(r'Type|\\|[&*]\w|<<', text))


def not_approved(current, trusted, tree, base, directory):
    """Keep the hidden findings that the base does not hide for the same rule, file and definition."""
    here, there = tree / directory, base / directory
    approved, groups, known = defaultdict(list), defaultdict(list), {}
    for item in trusted:
        approved[identity(item, there, here)].append(item)
    for item in current:
        groups[identity(item, here, there)].append(item)

    def count(items):
        return len(items) if items and items[0].per_file else len({item.place for item in items})

    def new_call(item):
        # The log does not say which call of a module it means. So each call that leads there must be on the base.
        if item.record and not item.calls:
            return ''
        if not known:
            known['here'], known['unreadable'] = module_calls(tree, base)
            known['there'], _ = module_calls(base, tree)
        if known['unreadable']:
            return UNREADABLE % ', '.join(known['unreadable'])
        return '' if calls_of(item, known['here'], directory) <= known['there'] else CALL

    def inside(item):
        # The place in a module, whichever call leads there.
        chain = json.loads(item.owner)[1] if item.owner else []
        return item.rule, without_version(item.file, here), tuple(name for name, _ in chain if not name.startswith('module.'))

    new, known_places = [], {inside(item) for item in trusted if item.calls}
    for key, items in groups.items():
        if key is None or count(items) > count(approved.get(key, ())):
            reason = CALL if key not in approved and items[0].calls and inside(items[0]) in known_places else COMMENT
        else:
            reason = next(filter(None, map(new_call, items)), '')
        if reason:
            for item in items:
                item.reason = reason if item.reason == COMMENT else item.reason
            new += items
    return new


# Trivy gives each rendered object of a chart to its checks. This one returns the object itself.
OBJECTS = """# METADATA
# title: Objects
# scope: package
# custom:
#   id: OBJECT
#   severity: LOW
#   input:
#     selector:
#       - type: kubernetes
package user.auto_code_scanning

import rego.v1

deny contains json.marshal(input)
"""
PLACE = '__defsec_metadata'


def object_text(value, line=1):
    """Write a rendered object as JSON, with each inner object on the line that Trivy names for it."""
    if isinstance(value, list):
        parts, opening, closing = [('', item) for item in value], '[', ']'
    elif isinstance(value, dict):
        parts, opening, closing = [(plain_json(key) + ': ', item) for key, item in value.items() if key != PLACE], '{', '}'
        parts.sort(key=lambda part: first_line(part[1]))
    else:
        return plain_json(value)
    text = ['\n' * (first_line(value) - line), opening]
    line = max(line, first_line(value))
    for number, (key, item) in enumerate(parts):
        inner = object_text(item, line)
        line += inner.count('\n')
        text += [', ' if number else '', key, inner]
    return ''.join([*text, closing])


def first_line(value):
    if isinstance(value, dict):
        return int((value.get(PLACE) or {}).get('startline') or 0)
    return min(filter(None, map(first_line, value)), default=0) if isinstance(value, list) else 0


def plain_json(value):
    """JSON that YAML reads in the same way, and that holds no ignore comment."""
    text = json.dumps(value, ensure_ascii=False)
    text = re.sub('[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]', lambda match: f'\\u{ord(match[0]):04x}', text)
    return re.sub('(?i)(?<=t)[rf](?=ivy|sec)', lambda match: f'\\u{ord(match[0]):04x}', text)


class Trivy:
    marker = TRIVY_MARKER

    def __init__(self, workspace, directory, work):
        self.workspace, self.directory, self.work = workspace, directory, work
        self.no_ignores = work / 'no-ignores'
        self.no_ignores.write_text('', encoding='utf-8')
        self.checks = None
        self.docker_rules = None
        self.copies = {}

    def skips_directories(self, tree):
        return any((tree / self.directory / name).is_dir() for name in SKIPPED_DIRECTORIES)

    def in_skipped_directory(self, tree, finding):
        """Is the finding in a skipped directory, or behind a file in one? A downloaded module can have such a name."""
        folder = tree / self.directory
        # A module of the index has its address in front of its folder.
        names = [name if (folder / name).is_file() else name[name.find('/.terraform/modules/') + 1:]
                 for name in (finding.file, *finding.callers)]
        return any(name.split('/')[0] in SKIPPED_DIRECTORIES and (finding.per_file or (folder / name).is_file()) for name in names)

    def unlogged_markers(self, tree, seen):
        """Look for ignore comments in the Dockerfiles and charts, because Trivy does not log what it ignores there."""
        root = tree / self.directory
        charts = {file for chart in root.rglob('Chart.yaml') for file in chart.parent.rglob('*')} if seen.charts else ()
        return any(TRIVY_MARKER.search(read(root, name) or b'') for name in seen.results) or any(
            TRIVY_MARKER.search(file.read_bytes()) for file in charts if file.is_file() and not file.is_symlink())

    def gate_log(self):
        """Return the ignored findings in the log of the scan that wrote the report."""
        log = Path(os.environ['SCAN_LOG_DIR'], 'trivy.log').read_text(encoding='utf-8', errors='replace')
        if SCAN_STARTED not in log:
            raise RuntimeError('The log of the normal Trivy scan is not complete')
        return self.logged(log)

    def load_checks(self):
        """Read ID, long ID and severity of each check from the bundle that the scans used."""
        if self.checks is None:
            self.checks = {}
            for path in Path(os.environ['TRIVY_CACHE_DIR'], 'policy/content').rglob('*.rego'):
                text = path.read_text(encoding='utf-8', errors='replace')
                fields = dict(re.findall(r'^#\s+(id|long_id|severity):\s*"?([\w-]+)"?\s*$', text, re.MULTILINE))
                if 'id' in fields and not path.name.endswith('_test.rego'):
                    self.checks[fields['id']] = fields.get('long_id', ''), fields.get('severity', '').upper()
        return self.checks

    def report_ids(self, name):
        """Trivy logs the long ID, which a few checks share, and reports the short one."""
        return [rule for rule, (long_name, _) in self.load_checks().items() if long_name == name]

    def beside(self, tree):
        """Skip everything next to the scanned directory."""
        options, folder = [], tree
        for part in Path(self.directory).parts:
            for entry in sorted(folder.iterdir()):
                # Trivy resolves a pattern from the working directory and reads the result as a glob.
                pattern = '/'.join(re.sub(r'[^\w .@+-]', '?', name) for name in entry.relative_to(tree.parent).parts)
                if entry.name == part:
                    continue
                if fnmatch.fnmatchcase(part, pattern.split('/')[-1]):
                    raise RuntimeError(f'Rename {entry.name}: this name also matches the scanned directory')
                kind = '--skip-dirs' if entry.is_dir() and not entry.is_symlink() else '--skip-files'
                options += [kind, f'../{pattern}']
            folder = folder / part
        return options

    def run(self, cwd, target, output, modules, *options):
        output.mkdir(parents=True)
        modules.mkdir(parents=True, exist_ok=True)
        report = output / 'report.json'
        # Trivy keeps downloaded modules under the temporary directory and reads them from there.
        result = subprocess.run(
            [program('trivy'), 'config', '--quiet=false', '--skip-version-check', '--exit-code', '0', '--format', 'json',
             '--include-non-failures', '--severity', ALL_SEVERITIES, '--ignorefile', str(self.no_ignores), *options,
             '--output', str(report), str(target)],
            cwd=cwd, env=dict(os.environ, TMPDIR=str(modules), TMP=str(modules), TEMP=str(modules)),
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode or SCAN_STARTED not in result.stderr:
            raise RuntimeError(f'Trivy did not complete (exit {result.returncode}): {result.stderr[-4000:]}')
        return json.loads(report.read_text(encoding='utf-8')), result.stderr

    def read(self, report, local=lambda name: name, folder=Path(), source=None):
        """Return the failures, and the number of results for each Dockerfile and rule.

        The source is the folder in which the report names its files.
        """
        findings, results = [], defaultdict(Counter)
        for entry in report.get('Results') or []:
            file, kind = local(entry['Target']), entry.get('Type')
            for record in entry.get('Misconfigurations') or []:
                rule = record.get('AVDID') or record.get('ID', '')
                if kind == 'dockerfile':
                    results[file][rule] += 1
                if record.get('Status') == 'PASS':
                    continue
                cause = record.get('CauseMetadata') or {}
                resource = re.sub(r'\[[^\]]*\]', '', cause.get('Resource') or '')
                steps = [(re.sub(r'\[[^\]]*\]', '', step.get('Resource') or ''), local(step.get('Filename') or ''))
                         for step in cause.get('Occurrences') or []]
                # Keep the folder of each caller, not its file name: a call can move to another file.
                chain = [(name, posixpath.dirname(without_version(caller, folder))) for name, caller in steps]
                if kind == 'cloudformation':
                    chain = []
                    if source and re.search(r':\d+(-\d+)?$', resource):
                        # Trivy gives the place where it has no name, and another resource can take that place.
                        resource = template_resource(source / entry['Target'], cause.get('StartLine', 0))
                findings.append(Finding(
                    rule, file, cause.get('StartLine', 0), cause.get('EndLine', 0),
                    json.dumps([resource, chain]) if resource else '', record.get('Message', ''),
                    (dict(entry, Target=file), original_text(record)), per_file=not resource and kind not in ('terraform', 'cloudformation'),
                    callers=[caller for _, caller in steps],
                    calls=[(name.removeprefix('module.'), caller) for name, caller in steps if name.startswith('module.')]))
        return findings, results

    def logged(self, log, local=lambda name: name):
        """List the ignored findings that a log names."""
        ignored = []
        for line in log.splitlines():
            if 'Ignore finding' not in line:
                continue
            match = TRIVY_LOG.search(line)
            rule, place = ('unknown-rule', 'unknown') if not match else (
                json.loads(value) if value.startswith('"') else value for value in match.groups())
            file, start, end = re.fullmatch(r'(.*?)(?::(\d+)(?:-(\d+))?)?', place, re.DOTALL).groups()
            ignored.append(Finding(rule, local(file), int(start or 0), int(end or start or 0)))
        return ignored

    def scan(self, tree, output, plain=False, wide=''):
        # Each pair of scans has its own downloaded modules: the second scan reads a copy without comments.
        modules = downloaded = output.parent / 'modules'
        if plain:
            modules = downloaded.with_name(downloaded.name + '-disabled')
            shutil.copytree(downloaded, modules, symlinks=True, ignore=shutil.ignore_patterns('.git'))
            disable_markers(modules, self.marker)
        # A wide scan starts one level above the tree, where no skipped name is at the top. A caller from outside the
        # scanned directory can hide a finding there, and without the neighbours a module of theirs cannot load.
        # So one wide scan reads the scanned directory alone, and one reads everything.
        target = '..' if wide else self.directory
        options = self.beside(tree) if wide == 'alone' else () if wide else ('--skip-dirs', GATE_SKIP_DIRS)
        report, log = self.run(tree, target, output, modules, *options)
        base = posixpath.normpath(f'{tree.name}/{self.directory}')

        def local(name):
            # Name files as the normal scan does: relative to the scanned directory.
            if wide and name.startswith(tree.name + '/'):
                name = posixpath.relpath(name, base)
            elif wide and '/.terraform/modules/' in name:  # A module of the index: its address, then its folder.
                name = name.replace(f'/{base}/', '/')
            copy = posixpath.normpath(posixpath.join(self.directory, name))
            return posixpath.relpath(self.copies[copy], self.directory) if copy in self.copies else name

        findings, results = self.read(report, local, tree / self.directory, tree.parent if wide else tree / self.directory)
        charts = []
        if plain:
            # Templates can write comments that are not in their text. So unlogged_findings() compares charts.
            if wide != 'all':
                charts = [item for item in findings if item.record[0].get('Type') == 'helm']
            findings = [item for item in findings if item.record[0].get('Type') != 'helm']
        elif wide != 'all' and any(path.name == 'Chart.yaml' or path.name.endswith(('.tgz', '.tar.gz'))
                                   for path in (tree / self.directory).rglob('*')):
            charts = self.scan_objects(tree, output, target, options, local)
        rows = [dict(entry, Target=local(entry['Target'])) for entry in report.get('Results') or [] if entry.get('Type') == 'helm']
        unloaded = [json.loads(place) if place.startswith('"') else place for place in NOT_LOADED.findall(log)]
        return Scan(findings, self.logged(log, local), results, charts, rows,
                    [local(re.sub(r':\d+(-\d+)?$', '', place)) for place in unloaded])

    def scan_objects(self, tree, output, target, options, local):
        """Scan the objects that the charts render, without the text around them, so without any comment."""
        (output / 'chart/templates').mkdir(parents=True)
        check = output / 'objects.rego'
        check.write_text(OBJECTS, encoding='utf-8')
        # The settings of the base can choose the scanners.
        only = () if (tree / 'trivy.yaml').exists() else ('--misconfig-scanners', 'helm')
        report, _ = self.run(tree, target, output / 'objects', output / 'modules', *options, *only,
                             '--config-check', str(check), '--check-namespaces', 'user')
        files, namespace = {}, 'user.auto_code_scanning'
        for entry in report.get('Results') or []:
            for record in entry.get('Misconfigurations') or []:
                if record.get('Namespace') == namespace and record['Status'] == 'FAIL':
                    name = f'templates/{len(files)}.yaml'
                    files[name] = local(entry['Target'])
                    (output / 'chart' / f'{len(files) - 1}.tpl').write_text(
                        object_text(json.loads(record['Message'])), encoding='utf-8')
                    # Without template syntax, Trivy reads the file as a plain manifest.
                    (output / 'chart' / name).write_text(f'{{{{ .Files.Get "{len(files) - 1}.tpl" }}}}\n', encoding='utf-8')
        if not files:
            return []
        (output / 'chart/Chart.yaml').write_text('apiVersion: v2\nname: objects\nversion: 0.1.0\n', encoding='utf-8')
        report, _ = self.run(tree, output / 'chart', output / 'objects-alone', output / 'modules', *only)
        entries = [dict(entry, Target=files[entry['Target']]) for entry in report.get('Results') or []
                   if entry.get('Type') == 'helm' and entry.get('Misconfigurations') and entry['Target'] in files]
        if len(entries) != len(files):
            raise RuntimeError('Trivy did not read every object of the Helm charts')
        return self.read({'Results': entries})[0]

    def load_docker_rules(self):
        """Scan a clean Dockerfile to learn which rules always leave a result."""
        if self.docker_rules is None:
            source = self.work / 'control-source'
            source.mkdir()
            (source / 'Dockerfile').write_text('FROM scratch\n', encoding='utf-8')
            report, _ = self.run(source, '.', self.work / 'control', self.work / 'control-modules')
            self.docker_rules = set(self.read(report)[1].get('Dockerfile', ()))
        return self.docker_rules

    def unlogged_findings(self, honoured, disabled, hidden):
        """List what Trivy ignored in charts and Dockerfiles, where it logs nothing."""
        missing = []
        for file, seen in honoured.results.items():
            expected = self.load_docker_rules() | set(disabled.results.get(file, ()))
            found = {item.rule for item in hidden if item.file == file}
            certain = expected <= set(disabled.results.get(file, ()))
            for rule in sorted(expected - set(seen) - found):
                severity = self.load_checks().get(rule, ('', ''))[1]
                missing.append(Finding(rule, file, 1, 1, per_file=True, record=(
                    {'Target': file, 'Class': 'config', 'Type': 'dockerfile'},
                    self.record(rule, severity if severity in ALL_SEVERITIES.split(',') else 'HIGH', 1, 1))))
            for item in (*hidden, *missing):
                if item.file == file:
                    item.certain = certain
        # A template can render another text in each run. So the number decides, and the text only selects.
        def more(items, shown, key):
            left, unseen = Counter(map(key, shown)), []
            for item in items:
                if left[key(item)]:
                    left[key(item)] -= 1
                else:
                    unseen.append(item)
            return [*unseen, *items][:max(len(items) - len(shown), 0)]

        def equal(item):
            # Trivy reports findings of one file with the same text as one. The end line of a rewritten object differs.
            return item.start, item.detail

        def distinct(items):
            return list({equal(item): item for item in items}.values())
        shown, plain, objects = (defaultdict(list) for _ in range(3))
        # Without a comment there is no second scan.
        without = honoured.findings if disabled is honoured else disabled.charts
        for group, items in ((shown, honoured.findings), (plain, without), (objects, honoured.charts)):
            for item in items:
                group[item.rule, item.file].append(item)
        for key in {**plain, **objects}:
            # Trivy merges equal findings in the same way in both scans, so the difference is what the comments hide.
            hides = more(plain[key], shown[key], lambda item: (item.place, item.detail))
            # A packed chart keeps its comments in the second scan, and a template can put a comment together.
            # The rendered objects show at least a part of what the second scan also leaves out.
            missing += [*hides, *more(distinct(objects[key]), distinct(plain[key]), equal)]
        return missing

    @staticmethod
    def record(rule, severity, start, end):
        return {'Type': 'Security Check', 'ID': rule, 'Severity': severity, 'Status': 'FAIL',
                'Title': 'A finding that the scan could not read',
                'Message': 'The scan with ignore comments disabled does not show the details.',
                'Resolution': 'Remove the ignore comment to see the finding.',
                'CauseMetadata': {'StartLine': start, 'EndLine': end}}

    def reported(self, rows):
        """Apply the severity and ignore-file settings of the normal scan."""
        policy = self.workspace / '.scan-tooling/.trivyignore'
        rows = [{key: value for key, value in row.items() if key != 'MisconfSummary'} for row in rows]
        if not rows:
            return []
        # An empty severity input means all severities, as it does for the normal scan.
        report = self.convert(rows, 'json',
                              '--severity', os.environ.get('SEVERITY') or ALL_SEVERITIES,
                              '--ignorefile', str(policy if policy.is_file() else self.no_ignores))
        return [row for row in report.get('Results') or [] if row.get('Misconfigurations')]

    def left_out(self, normal):
        """Return what the scan of the commit shows and the report of the normal scan does not."""
        report = json.loads((self.workspace / 'trivy-iac-results.json').read_text(encoding='utf-8'))
        shown = self.read({'Results': self.reported(map(row_of, normal.findings))})[0]
        missing = subtract(shown, self.read(report)[0], key='definition')

        # Trivy does not log what it ignores in a chart. But each rule passes or fails for each object, and a passed
        # result cannot be ignored. So the report of the normal scan must hold as many results as this one.
        def count(rows):
            return Counter((row['Target'], record.get('AVDID') or record['ID'], record.get('Severity', ''))
                           for row in rows if row.get('Type') == 'helm' for record in row.get('Misconfigurations') or [])
        known = {(item.file, item.rule) for item in missing}
        # `trivy convert` drops passed results.
        rows = [dict(row, Misconfigurations=[dict(record, Status='FAIL') for record in row.get('Misconfigurations') or []])
                for row in normal.rows]
        for file, rule, severity in sorted(count(self.reported(rows)) - count(report.get('Results') or [])):
            if (file, rule) not in known:
                missing.append(Finding(rule, file, 1, 1, per_file=True, record=(
                    {'Target': file, 'Class': 'config', 'Type': 'helm'}, self.record(rule, severity, 1, 1))))
        for item in missing:
            item.reason = CHANGED
        return missing

    def add(self, findings):
        """Extend both reports of the normal scan."""
        rows = self.reported(row_of(explained(item)) for item in findings if item.record)
        for item in findings:
            if not item.record:  # Only the log names it. Its severity is not certain.
                item.record = {'Target': item.file, 'Class': 'config', 'Type': 'terraform'}, self.record(
                    item.rule, 'HIGH', item.start, item.end)
                rows.append(dict(item.record[0], Misconfigurations=[explained(item).record[1]]))
        if not rows:
            return []
        path, sarif_path = self.workspace / 'trivy-iac-results.json', self.workspace / 'trivy-iac-results.sarif'
        report = json.loads(path.read_text(encoding='utf-8'))
        report['Results'] = [*(report.get('Results') or []), *rows]
        # The SARIF file of the normal scan holds all severities, so extend it and do not rebuild it.
        sarif = json.loads(sarif_path.read_text(encoding='utf-8'))
        run, new = sarif['runs'][0], self.convert(rows, 'sarif')['runs'][0]
        rules = run['tool']['driver'].setdefault('rules', [])
        numbers = {rule['id']: number for number, rule in enumerate(rules)}
        for rule in new['tool']['driver'].get('rules') or []:
            if rule['id'] not in numbers:
                numbers[rule['id']] = len(rules)
                rules.append(rule)
        run['results'] = [*(run.get('results') or []),
                          *(dict(item, ruleIndex=numbers[item['ruleId']]) for item in new.get('results') or [])]
        write_text(path, json.dumps(report, indent=2))
        write_text(sarif_path, json.dumps(sarif, indent=2))
        return [(row['Target'], record['CauseMetadata'].get('StartLine', 0), record['ID'])
                for row in rows for record in row['Misconfigurations']]

    def convert(self, rows, form, *options):
        source, target = self.work / 'convert.json', self.work / f'converted.{form}'
        # Trivy converts only a report that names what it scanned.
        report = {'SchemaVersion': 2, 'ArtifactName': self.directory, 'ArtifactType': 'filesystem', 'Results': rows}
        source.write_text(json.dumps(report), encoding='utf-8')
        subprocess.run([program('trivy'), 'convert', '--quiet', '--exit-code', '0', '--format', form, *options,
                        '--output', str(target), str(source)], cwd=self.workspace, check=True, capture_output=True)
        return json.loads(target.read_text(encoding='utf-8'))


def row_of(finding):
    return dict(finding.record[0], Misconfigurations=[finding.record[1]])


def explained(finding):
    """Say in the finding itself why the scan reports it."""
    entry, record = finding.record
    key = 'message' if 'message' in record else 'Message'
    return Finding(*finding.place, record=(entry, {**record, key: f'{PREFIX}{finding.reason} {record.get(key) or ""}'.strip()}))


class TFLint:
    marker = TFLINT_MARKER

    def __init__(self, workspace, directory, work):
        self.workspace, self.directory = workspace, directory

    @staticmethod
    def report_ids(name):
        return [name]

    @staticmethod
    def skips_directories(tree):
        return False

    @staticmethod
    def unlogged_markers(tree, seen):
        return False

    @staticmethod
    def unlogged_findings(honoured, disabled, hidden):
        return []

    @staticmethod
    def left_out(normal):
        return []

    def folders(self, tree):
        return sorted({path.parent for path in (tree / self.directory).rglob('*.tf')
                       if path.is_file() and not path.is_symlink()})

    @staticmethod
    def logged(log, local):
        """List the ignored findings that a log names."""
        ignored = []
        for line in log.splitlines():
            if ' is ignored by tflint-ignore' not in line:
                continue
            match = TFLINT_LOG.search(line)
            name, start, end, rule = match.groups() if match else ('unknown', 0, 0, 'unknown-rule')
            ignored.append(Finding(rule, local(name), int(start), int(end or start)))
        return ignored

    def gate_log(self):
        """Return the ignored findings in the logs of the scan that wrote the report. Each scanned folder has one."""
        scanned, logs = Path(os.path.realpath(self.workspace / self.directory)), {}

        def local(name):
            return Path(os.path.relpath(self.workspace / name, scanned)).as_posix()

        for path in Path(os.environ['SCAN_LOG_DIR']).glob('*.directory'):
            folder = os.path.relpath(path.read_text(encoding='utf-8'), scanned)
            logs[Path(folder).as_posix()] = path.with_suffix('.log').read_text(encoding='utf-8', errors='replace')
        for folder in self.folders(self.workspace):
            name = folder.relative_to(self.workspace / self.directory).as_posix()
            if '[INFO]' not in logs.get(name, ''):
                raise RuntimeError(f'The log of the normal TFLint scan is not complete for the folder {name}')
        return [item for log in logs.values() for item in self.logged(log, local)]

    def scan(self, tree, output, plain=False, wide=''):
        findings, ignored = [], []

        def local(name):
            # TFLint names files relative to the working directory, not to --chdir.
            name = os.path.relpath(name, tree) if os.path.isabs(name) else name
            return posixpath.relpath(posixpath.normpath(name.replace('\\', '/')), self.directory)

        for folder in self.folders(tree):
            result = subprocess.run(
                [program('tflint'), f'--config={self.workspace / ".scan-tooling/.tflint.hcl"}', f'--chdir={folder}',
                 '--format=json'],
                cwd=tree, env=dict(os.environ, TFLINT_LOG='info'),
                capture_output=True, text=True, encoding='utf-8', errors='replace')
            if result.returncode not in (0, 2) or '[INFO]' not in result.stderr:
                raise RuntimeError(f'TFLint did not complete in {folder.relative_to(tree)} '
                                   f'(exit {result.returncode}): {(result.stdout + result.stderr)[-4000:]}')
            for issue in json.loads(result.stdout).get('issues') or []:
                place = issue.get('range') or {}
                findings.append(Finding(
                    issue['rule']['name'], local(place.get('filename', '')), (place.get('start') or {}).get('line', 0),
                    (place.get('end') or {}).get('line', 0), '', issue.get('message', ''), (None, original_text(issue))))
            ignored += self.logged(result.stderr, local)
        return Scan(findings, ignored)

    def add(self, findings):
        path = self.workspace / 'tflint-results.json'
        report = json.loads(path.read_text(encoding='utf-8'))
        for item in findings:
            name = posixpath.normpath(posixpath.join(self.directory, item.file))
            if not item.record:
                item.record = None, {
                    'rule': {'name': item.rule, 'severity': 'error', 'link': ''}, 'callers': [],
                    'message': 'The scan with ignore comments disabled does not show the details.',
                    'range': {'filename': name, 'start': {'line': item.start, 'column': 1},
                              'end': {'line': item.end, 'column': 1}}}
            issue = explained(item).record[1]
            place = dict(issue.get('range') or {})
            report['issues'].append(dict(issue, reported_file=place.get('filename', ''), range=dict(
                place, filename=scanner_path(name, 'tflint', str(self.workspace), self.directory))))
        write_text(path, json.dumps(report, indent=2))
        return [(item.file, item.start, item.rule) for item in findings]


def plain_text(value):
    """Source text must not start a workflow command."""
    text = ''.join(character if character.isprintable() else '?' for character in str(value))
    return text.replace('##[', '# #[')


def print_error(error):
    """Show the reason of a failure. The bar keeps a line of scanner output from being read as a command."""
    lines = str(error).splitlines()
    for output in (getattr(error, 'stderr', None), getattr(error, 'stdout', None)):
        text = output.decode('utf-8', errors='replace') if isinstance(output, bytes) else output or ''
        lines += text.splitlines()[-40:]
    for line in lines:
        print(f'| {plain_text(line)}')


def review(tool, workspace, directory, commit):
    if not re.fullmatch(r'[0-9a-fA-F]{40,64}', commit):
        raise ValueError('A full trusted commit SHA is required')
    if git(workspace, 'rev-parse', 'HEAD').decode().strip() == commit:
        print('The scanned commit is the trusted commit: its ignore comments are approved.')
        return []
    # Keep the name as given: resolving a link here would scan another path than the normal scan did.
    directory = Path(os.path.relpath(workspace / directory, workspace)).as_posix()
    if directory == '..' or directory.startswith('../') or Path(directory).is_absolute():
        raise ValueError('The scanned directory must be inside the checkout')
    with tempfile.TemporaryDirectory(dir=os.environ.get('RUNNER_TEMP') or None) as folder:
        work = Path(folder).resolve()
        scanner = {'trivy': Trivy, 'tflint': TFLint}[tool](workspace, directory, work)
        current, trusted = work / 'current-source' / 'tree', work / 'trusted-source' / 'tree'
        scanner.copies = export_source(workspace, commit, current)
        wide = scanner.skips_directories(current)
        # Below the root, a restored policy file is a template of the base, and its comments are approved.
        gate = [item for item in scanner.gate_log() if not restored_template(workspace, current, directory, item.file)]
        normal, hidden = hidden_findings(scanner, current, work / 'current', wide, gate)
        new, lost = scanner.left_out(normal), []
        indexes = changed_module_indexes(workspace, commit, directory) if tool == 'trivy' else {}
        if indexes:
            print('::notice::This pull request changes .terraform/modules/modules.json. The normal scan uses the version of '
                  'the base branch, and one more scan uses the version of the pull request.')
            own = work / 'own-index-source' / 'tree'
            shutil.copytree(current, own, symlinks=True)
            use_module_indexes(workspace, commit, own, 'HEAD')
            with_own, more = hidden_findings(scanner, own, work / 'own-index', wide)
            shown = subtract(with_own.findings, normal.findings)
            for item in shown:
                item.reason = INDEX
            new += shown
            hidden += subtract(more, hidden)
            lost = not_loaded(with_own, normal, [name for name, present in indexes.items() if present], directory)
        if hidden:
            approved, scanner.copies = [], {}
            try:
                export_commit(workspace, commit, trusted)
                if (trusted / directory).is_dir():
                    approved = hidden_findings(scanner, trusted, work / 'trusted', wide)[1]
            except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as error:
                print('::warning::The base commit could not be scanned, so none of its ignore comments count as '
                      'approved. Repair the base branch first, then update this branch.')
                print_error(error)
            new = not_approved(hidden, approved, current, trusted, directory) + new
        added = report_new(scanner, tool, new) if new else []
        if not new:
            print(f'The source hides no finding that the base commit does not hide ({len(hidden)} approved).')
        if lost:
            raise RuntimeError(
                f'Trivy could not load a module that is called in {", ".join(lost)}, so it did not check that module. '
                'This pull request adds or changes .terraform/modules/modules.json there. Commit the folder of each module '
                'that this file names, or remove the file and use a module source that this job can download.')
        return added


def report_new(scanner, tool, new):
    added = scanner.add(new)
    print(f'New hidden findings: {len(new)}. Added to the report: {len(added)}. '
          'The severity and ignore-file settings of the scan leave out the others.')
    for file, line, rule in added:
        print(plain_text(f'- {file}:{line} {rule}'))
    if added:
        for reason, count in Counter(item.reason for item in new).items():
            print(plain_text(f'{count} of them: {reason}'))
        print(f'::warning::The normal {tool} scan does not show {len(added)} finding(s) of this pull request. '
              'They are now in the report. Fix them, or approve them on the base branch: ' + GUIDE)
        if any(item.reason == COMMENT for item in new):
            print('If the base branch already has the ignore comment, update this branch from the base branch.')
    return added


def main():
    workspace = Path(os.environ['GITHUB_WORKSPACE']).resolve()
    try:
        if sys.argv[1] == 'use-base-module-index':
            use_module_indexes(workspace, os.environ['TRUSTED_POLICY_SHA'], workspace)
        elif sys.argv[1] == 'restore-module-index':
            use_module_indexes(workspace, os.environ['TRUSTED_POLICY_SHA'], workspace, 'HEAD')
        else:
            review(sys.argv[1], workspace, os.environ['TERRAFORM_DIRECTORY'], os.environ['TRUSTED_POLICY_SHA'])
    except Exception as error:  # Any failure must stop the job with a reason.
        print('::error::The review of hidden findings did not complete, so this check fails.')
        print_error(f'{type(error).__name__}: {error}' if not isinstance(error, subprocess.CalledProcessError) else error)
        sys.exit(1)


if __name__ == '__main__':
    main()
