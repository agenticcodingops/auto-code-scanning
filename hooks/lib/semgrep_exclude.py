#!/usr/bin/env python3
"""Select the staged files that languages.<name>.semgrep_hook_exclude keeps from Semgrep.

Usage: semgrep_exclude.py <language> <scan-config.yaml> <NUL-delimited path list>
Prints the zero-based position of each excluded path, one per line. Positions, not
names, so that no console encoding can change which file a shell leaves out.

Semgrep does not apply .semgrepignore to explicit targets, and the hooks do not either:
that file is already present in repositories where it never affected these hooks, so
reading it now would silently stop scanning files.
"""
from pathlib import Path
import re
import runpy
import sys

# Run the sibling from its source, for the reasons given in working_dir.py.
_reader = runpy.run_path(str(Path(__file__).resolve().with_name('scan_config.py')))
EXCLUDE_KEY, load_scan_config = _reader['EXCLUDE_KEY'], _reader['load_scan_config']


def compile_pattern(pattern):
    """Translate a validated pattern: `*` stays inside one name, `**` spans directories."""
    parts = pattern.split('/')
    # Repeated `**` parts mean what one does, and each multiplies the matching time.
    parts = [part for index, part in enumerate(parts) if not (part == '**' and parts[index - 1:index] == ['**'])]
    expression = ''
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == '**':
            expression += '.+' if last else '(?:[^/]+/)*'
        else:
            name = '[^/]*'.join(map(re.escape, part.split('*')))
            # Atomic: a name ends at its slash, so matching never goes back into it.
            expression += name if last else f'(?>{name}/)'
    return re.compile(expression, re.DOTALL)


def excluded(config, language, names):
    # Without the key, a config problem unrelated to this list must not affect the scan.
    if EXCLUDE_KEY.encode() not in Path(config).read_bytes():
        return []
    settings = load_scan_config(config).get('languages', {}).get(language, {})
    patterns = [compile_pattern(pattern) for pattern in settings.get(EXCLUDE_KEY, [])]
    return [index for index, name in enumerate(names) if any(p.fullmatch(name) for p in patterns)]


if __name__ == '__main__':
    try:
        language, config, listing = sys.argv[1:]
        paths = [name.decode('utf-8', 'surrogateescape')
                 for name in Path(listing).read_bytes().split(b'\0') if name]
        for position in excluded(config, language, paths):
            print(position)
    except (OSError, ValueError, ImportError) as exc:
        print('[scan-config] ERROR: ' + ' '.join(str(exc).splitlines()), file=sys.stderr)
        raise SystemExit(1)
