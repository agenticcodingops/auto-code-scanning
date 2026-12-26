# Mutation testing (maintainers)

Two small files decide whether a commit is blocked or a fix is pushed:
`scripts/check-fix-allowlist.py` and `scripts/scan_policy.py`. Mutation testing changes
them a little at a time, for example by flipping a comparison, and checks that a test
fails each time. A change that no test notices is a **survivor**.

The [Mutation tests workflow](../../.github/workflows/mutation-tests.yml) runs every
Tuesday at 07:41 UTC and on manual dispatch. It does not run on pull requests.

## Run it

Linux or macOS, Python 3.11, in an environment outside the checkout:

```bash
python -m pip install --require-hashes -r .github/requirements/mutation.txt
python tests/python/mutate_gate.py --survivors
```

[`mutate_gate.py`](../../tests/python/mutate_gate.py) works on a temporary copy, so the
real scripts are not changed. A mutant that times out is run again, alone, before it is
scored. The run fails when no mutant ran, or when it differs from
[`mutation_baseline.json`](../../tests/python/mutation_baseline.json):

- the number of mutants is not the recorded one;
- a mutant is not detected and is not one of the accepted survivors;
- an accepted survivor no longer survives;
- more mutants time out than recorded.

Limits of the score:

- Only tests that import the module in the same process count. A test that runs a script
  as a subprocess runs the unchanged original.
- mutmut changes function bodies only. Module-level values, such as the regular
  expressions in `scan_policy.py`, are not mutated.
- mutmut makes no mutants for a decorated function. A decorator added to a function
  takes it out of the run, which shows up as a changed number of mutants.
- mutmut does not change the arguments of `isinstance()` or `len()`. Both scripts use
  `isinstance` to fail closed on a wrong shape, so a score of 100% says nothing about the
  types checked there.
- A mutant that loops for ever is stopped by a time limit and counts as detected. It is
  counted apart, up to the recorded number for each file.
- Python does not keep the order of a set between runs. A test that depends on that order
  can detect a mutant in one run and miss it in the next, so set the order in the test.

## Scores

| File | At the start | Recorded |
|---|---|---|
| `check-fix-allowlist.py` | 63 of 176 (35.80%) | 176 of 176 (100%) |
| `scan_policy.py` | 1014 of 1304 (77.76%) | 1251 of 1304 (95.94%) |

Recorded time-outs: none for `check-fix-allowlist.py`, 3 for `scan_policy.py`. Two mutants
of `hcl_string_end` always loop for ever; a third ran over the limit in some runs.

## Changing the recorded score

Add a test for each new survivor. If no test can tell the mutant from the original, add it
to `accepted` in `mutation_baseline.json` with its function, diff and reason: the failing
run prints the function and diff as JSON. Remove an entry that no longer survives. A change
to either script, or to the mutmut version, changes the number of mutants, so record the
counts again in the same pull request. Lowering the score needs a reason in that pull
request.

## Survivors that cannot be detected

`check-fix-allowlist.py` has none. The 53 in `scan_policy.py` behave the same as the
original code. `mutate_gate.py --survivors` prints each one, and the baseline holds each
with its reason. The numbers below add to 53.

| Change | Where | Count | Why no test can tell |
|---|---|---|---|
| `"utf-8"` to `"UTF-8"` | `baseline_keys`, `suppression_file`, `load_suppression_entries`, `occurrence_fingerprint`, `local_inline_base`, `git_source_prefix` (1 each), `checkov_checks` (5), `module_resource_address` (2) | 13 | Codec names are not case sensitive. |
| `text=True` set to `None` or `False`, or removed | `local_inline_base` | 3 | `subprocess.run` uses text mode whenever `encoding` or `errors` is given. |
| `encoding="utf-8"` set to `None`, or removed | `local_inline_base` | 2 | The only value used is a hexadecimal commit ID, which every locale decodes alike, and `errors="replace"` stops a decoding error. |
| `.rstrip('\r\n')` to `.rstrip(None)` or `.rstrip('XX\r\nXX')` | `git_source_prefix` | 2 | `git rev-parse --show-prefix` prints nothing, or a path ending in `/` and a newline, so each form removes only the newline. |
| `'--'` to `'XX--XX'` | `checkov_checks` | 1 | The extra word is read as one more path that matches no `.tf` file; the real path is still listed. |
| `content = None` to `""` | `checkov_checks` | 1 | Every reader uses `content or ''`. |
| `.get('skipped_checks', [])` default | `checkov_checks` | 2 | The function has already returned when the key is missing. |
| `or ''` to `or 'XXXX'` | `checkov_checks`, `module_resource_address` | 2 | Neither string holds a block, so both parse to nothing. |
| `resource = None` to `""` | `checkov_checks` | 1 | Neither is ever a definition address. |
| `call = None` to `""` | `module_resource_address` | 1 | It is only tested for truth. |
| `False` to `None` for `trusted`, in `module_sources` and `module_target` | `module_resource_address` | 3 | The flag is only tested for truth. As a cache key `None` only reads the same unchanged files once more. |
| Cache key `'caller'` renamed | `module_resource_address` | 2 | Any marker that is not a path keeps these keys apart from the others. |
| Cache key test `'roots'` renamed | `module_resource_address` | 2 | The same set of directories is worked out again; only speed changes. |
| `resolved.append(False)` to `append(None)`, and `approved = False` to `None` | `module_resource_address` | 3 | The value is only tested for truth. |
| `break` to `return` after `resolved.append(False)` | `module_resource_address` | 2 | Once a false entry is in the list the result is `None`, whatever the other roots add. |
| `trusted = None` to `""` | `module_resource_address` | 1 | It is compared with a path, which equals neither. |
| `finding.get("line", 0)` default `None` | `occurrence_fingerprint` | 2 | `int(None)` raises, which returns `None`, as line 0 does. |
| `ensure_ascii=True` removed | `occurrence_fingerprint` | 1 | `True` is the default. |
| `data.get("suppressions", {})` default `None` | `suppression_file` | 2 | The next statement turns `None` into `{}`. |
| Module name `_suppression_validator` changed | `load_suppression_entries` | 2 | The module is not registered under that name and nothing reads it. |
| First values of `source_state` and `source_count` | `terraform_inline_skips` | 2 | Both are set again at the opening brace of every top-level block, before they are read. |
| `address = None` to `""` | `terraform_inline_skips` | 1 | It is only tested for truth. |
| `source_state = 0` to `None` | `terraform_inline_skips` | 2 | The value is only compared with 1 and 2. |
