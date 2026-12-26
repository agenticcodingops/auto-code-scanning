"""Fix-loop path-gate tests (the security-critical gate).

Asserts that the autonomous fix-loop allowlist gate:
  * passes files inside fix_loop.allowlist_paths,
  * rejects a patch touching .github/ (-> needs-human-review),
  * fails CLOSED on a security-sensitive substring even inside an allowlisted dir,
  * rejects paths outside the allowlist,
  * rejects the whole set if any single file is bad.
"""
import io
import subprocess
import sys
from pathlib import Path

import pytest

import check_fix_allowlist as gate  # noqa: E402 (pre-imported in conftest)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG = REPO_ROOT / "scan-config.yaml"

# Mirror scan-config.yaml fix_loop defaults so the unit tests are config-free.
ALLOW = ["src/", "tests/", "app/", "lib/"]
GATED = ["auth", "payment", "crypto", "security", "identity", "secret", "credential",
         ".github/", ".claude/", "hooks", "lefthook.yml", "scan-and-fix.ps1", "scripts/", ".env", "license"]


def test_allowlisted_path_passes():
    ok, reason = gate.check(["src/app.cs"], ALLOW, GATED)
    assert ok, reason


def test_github_workflow_is_rejected():
    ok, reason = gate.check([".github/workflows/ci.yml"], ALLOW, GATED)
    assert not ok
    assert ".github" in reason


def test_sensitive_substring_inside_allowlist_fails_closed():
    # Inside an allowlisted dir but contains 'auth' -> gated.
    ok, reason = gate.check(["src/AuthService.cs"], ALLOW, GATED)
    assert not ok
    assert "gated" in reason.lower()


def test_outside_allowlist_is_rejected():
    ok, reason = gate.check(["docs/readme.md"], ALLOW, GATED)
    assert not ok
    assert "allowlist" in reason.lower()


def test_one_bad_file_rejects_the_whole_set():
    ok, reason = gate.check(["src/ok.cs", ".claude/settings.json"], ALLOW, GATED)
    assert not ok


def test_leading_dot_slash_is_normalised():
    ok, _ = gate.check(["./src/app.cs"], ALLOW, GATED)
    assert ok


def test_cli_against_real_config_rejects_github():
    """End-to-end CLI run against the repo's actual scan-config.yaml."""
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "check-fix-allowlist.py"),
         "--config", str(CONFIG), ".github/workflows/x.yml"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 1
    assert "GATED" in proc.stdout


def test_cli_against_real_config_allows_src():
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "check-fix-allowlist.py"),
         "--config", str(CONFIG), "src/app.cs"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert "OK" in proc.stdout


# The tests below call the gate in this process, so that the mutation run (mutate_gate.py) can see them.
# They compare whole messages and exit codes: both are what the workflow and a maintainer act on.

class _Stdin(io.StringIO):
    def __init__(self, text, tty=False):
        super().__init__(text)
        self.tty = tty

    def isatty(self):
        return self.tty


def _config(tmp_path, text):
    path = tmp_path / "scan-config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _run(capsys, *args):
    code = gate.main(["check-fix-allowlist.py", *args])
    return code, capsys.readouterr().out


@pytest.mark.parametrize("path, expected", [
    ("src/app.cs", "src/app.cs"),
    ("src\\app\\a.cs", "src/app/a.cs"),
    ("./src/a", "src/a"),
    ("././src/a", "src/a"),
    (".\\src\\a", "src/a"),
    ("src/", "src"),
    ("src//", "src"),
    ("src/XX", "src/XX"),
    ("XX/src", "XX/src"),
    (".env", ".env"),
])
def test_norm(path, expected):
    assert gate._norm(path) == expected


@pytest.mark.parametrize("path", ["a", "src/app.cs", "./a", "././a", ".\\a", "a\\b", ".env", "XX", "X/a"])
def test_valid_file_path(path):
    assert gate._valid_path(path) is True


@pytest.mark.parametrize("path", [
    "", "./", "/a", "a/", "a//b", ".", "..", "a/./b", "a/../b", "..\\a", "c:/a", "a/b:c", "a\0b",
])
def test_invalid_file_path(path):
    assert gate._valid_path(path) is False


def test_only_a_directory_entry_may_end_in_one_slash():
    assert gate._valid_path("src/", directory=True) is True
    assert gate._valid_path("src\\", directory=True) is True
    assert gate._valid_path("src/") is False
    assert gate._valid_path("src//", directory=True) is False
    assert gate._valid_path("/", directory=True) is False


@pytest.mark.parametrize("file_path, allow_path, expected", [
    ("src/a", "src", True),
    ("src/a", "src/", True),
    ("src", "src", True),
    ("api/src-malicious/x", "api/src", False),
    ("src/a", "", False),
    ("src/a", "src//", False),
    ("src/../a", "src", False),
    ("other", "src", False),
])
def test_within(file_path, allow_path, expected):
    assert gate._within(file_path, allow_path) is expected


@pytest.mark.parametrize("files, expected", [
    ([], (True, "")),
    (["src/a.cs"], (True, "")),
    (["../a"], (False, "invalid relative path: ../a")),
    (["./docs/a"], (False, "non-fixable path (outside allowlist): docs/a")),
    (["src/AUTH.cs"], (False, "security-sensitive path (gated): src/AUTH.cs")),
])
def test_check_reasons(files, expected):
    assert gate.check(files, ["src/"], ["", "auth"]) == expected


@pytest.mark.parametrize("text, expected", [
    ("fix_loop:\n  allowlist_paths: [src/, 7]\n  gated_paths: [AUTH, 8]\n", (["src/", "7"], ["auth", "8"])),
    ("fix_loop:\n  allowlist_paths: [src/]\n", (["src/"], [])),
    ("fix_loop:\n  gated_paths: [a]\n", ([], ["a"])),
    ("fix_loop: {}\n", ([], [])),
    ("other: 1\n", ([], [])),
    ("", ([], [])),
    ("[]\n", ([], [])),  # an empty document of any kind reads as no settings, so the empty allowlist gates
])
def test_load_fix_loop(tmp_path, capsys, text, expected):
    assert gate._load_fix_loop(_config(tmp_path, text)) == expected
    assert capsys.readouterr().out == ""


def test_config_is_read_as_utf8_whatever_the_locale(tmp_path, monkeypatch):
    path = _config(tmp_path, "fix_loop:\n  allowlist_paths: [caf\u00e9/]\n")
    real = Path.read_text
    seen = []

    def read_text(self, *args, **kwargs):
        seen.append(kwargs.get("encoding"))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    assert gate._load_fix_loop(path) == (["caf\u00e9/"], [])
    assert seen == ["utf-8"]


def _load_fails(capsys, path):
    with pytest.raises(SystemExit) as stopped:
        gate._load_fix_loop(path)
    assert stopped.value.code == 2
    return capsys.readouterr().out


def test_missing_config_fails_closed(tmp_path, capsys):
    path = tmp_path / "absent.yaml"
    assert _load_fails(capsys, path) == f"GATED: {path} not found (fail closed)\n"


def test_missing_yaml_library_fails_closed(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "yaml", None)
    assert _load_fails(capsys, _config(tmp_path, "")) == (
        "GATED: PyYAML not available to read fix_loop config (fail closed)\n")


def test_unparsable_config_fails_closed(tmp_path, capsys):
    path = _config(tmp_path, "fix_loop: [\n")
    out = _load_fails(capsys, path)
    assert out.startswith(f"GATED: cannot read/parse {path}: while parsing")
    assert out.endswith(" (fail closed)\n")


@pytest.mark.parametrize("text, problem", [
    ("- a\n", "top-level is not a mapping"),
    ("fix_loop: [a]\n", "'fix_loop' is not a mapping"),
])
def test_wrong_config_shape_fails_closed(tmp_path, capsys, text, problem):
    path = _config(tmp_path, text)
    assert _load_fails(capsys, path) == f"GATED: {path} {problem} (fail closed)\n"


ONLY_SRC = "fix_loop:\n  allowlist_paths: [src/]\n  gated_paths: [auth]\n"


def test_main_allows_and_counts_the_files(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", _Stdin("docs/never-read\n"))
    config = str(_config(tmp_path, ONLY_SRC))
    assert _run(capsys, "--config", config, "src/a", "src/b") == (
        0, "OK: all 2 changed file(s) within allowlist and clear of gated paths\n")


def test_main_rejects_with_the_reason(tmp_path, capsys):
    config = str(_config(tmp_path, ONLY_SRC))
    assert _run(capsys, "--config", config, "src/auth") == (
        1, "GATED: security-sensitive path (gated): src/auth\n")


def test_main_reads_one_file_per_line_from_a_pipe(tmp_path, capsys, monkeypatch):
    config = str(_config(tmp_path, ONLY_SRC))
    monkeypatch.setattr(sys, "stdin", _Stdin("src/a b\n\nsrc/c\n"))
    assert _run(capsys, "--config", config) == (
        0, "OK: all 2 changed file(s) within allowlist and clear of gated paths\n")
    monkeypatch.setattr(sys, "stdin", _Stdin("docs/a\n"))
    assert _run(capsys, "--config", config) == (1, "GATED: non-fixable path (outside allowlist): docs/a\n")


def test_main_does_not_wait_on_a_terminal(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", _Stdin("docs/a\n", tty=True))
    assert _run(capsys, "--config", str(_config(tmp_path, ONLY_SRC))) == (
        0, "OK: all 0 changed file(s) within allowlist and clear of gated paths\n")


def test_main_gates_when_the_allowlist_is_empty(tmp_path, capsys):
    config = str(_config(tmp_path, "fix_loop: {}\n"))
    assert _run(capsys, "--config", config, "src/a") == (
        1, "GATED: fix_loop.allowlist_paths is empty (fail closed)\n")


def test_main_reads_scan_config_yaml_from_the_working_directory_by_default(tmp_path, capsys, monkeypatch):
    _config(tmp_path, ONLY_SRC)
    monkeypatch.chdir(tmp_path)
    assert _run(capsys, "src/a")[0] == 0


def test_main_help_names_the_stdin_form(capsys):
    with pytest.raises(SystemExit) as stopped:
        gate.main(["check-fix-allowlist.py", "--help"])
    assert stopped.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert " changed files (or pass on stdin, one per line) " in out
