"""The CI scope classifier is deny by default: only docs-only changes skip the self-tests."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/ci_scope.py"
spec = importlib.util.spec_from_file_location("ci_scope", SCRIPT)
ci_scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_scope)

DOCS = ["docs/README.md", "docs/site/facts.md", "docs/image.png", "README.md", "CHANGELOG.md", "LICENSE",
        "archive/specs/002-scan-fix-platform/plan.md", ".github/ISSUE_TEMPLATE/config.yml",
        ".github/pull_request_template.md"]


@pytest.mark.parametrize("paths", [DOCS, *[[path] for path in DOCS]])
def test_docs_only_is_not_applicable(paths):
    decision, reason = ci_scope.classify(paths)
    assert decision == "not-applicable"
    assert reason


@pytest.mark.parametrize("path", [
    "scripts/scan_reports.py", "scripts/prepare_scan_policy.py", "scripts/safe_io.py",
    "scripts/validate-suppressions.py", "hooks/lib/common.sh", "hooks/lib/new.py",
    "schemas/scan-config.schema.json", "schemas/new.json", "templates/workflows/new.yml", "version.txt",
    "configs/azure/.checkov.yaml", "tests/fixtures/csharp-pass/Clean.cs", ".github/workflows/ci.yml",
    ".github/scripts/ci_scope.py", ".github/zizmor.yml",
    # Unknown top-level files, and near misses of each allowlist entry.
    "new-file", "new.yaml", "docs", "docsx/a.md", "scripts/README.md", "templates/docs/a.md", "LICENSE.txt",
    "archive.tar", ".github/ISSUE_TEMPLATE", ".github/pull_request_template.md.py", "readme.md/run.py",
])
def test_any_other_path_applies(path):
    assert ci_scope.classify([path])[0] == "applies"
    assert ci_scope.classify([*DOCS, path])[0] == "applies"


def test_empty_diff_applies():
    assert ci_scope.classify([])[0] == "applies"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(message):
        git("add", "-A")
        git("commit", "-q", "--no-verify", "--allow-empty", "-m", message)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts/tool.py").write_text("print('tool')\n" * 20, encoding="utf-8")
    return tmp_path, git, commit, commit("base")


def run(tmp_path, event, base, head):
    """Run the script as the workflow does; return its outputs and its summary."""
    output, summary = tmp_path / "output.txt", tmp_path / "summary.md"
    env = dict(os.environ, GITHUB_EVENT_NAME=event, BASE_SHA=base, HEAD_SHA=head,
               GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary))
    subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, env=env, check=True, capture_output=True)
    lines = output.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines), summary.read_text(encoding="utf-8")


def test_pull_request_with_docs_only(repo):
    tmp_path, _, commit, base = repo
    (tmp_path / "docs/a.md").write_text("a\n", encoding="utf-8")
    outputs, summary = run(tmp_path, "pull_request", base, commit("docs"))
    assert outputs == {"self_tests": "not-applicable", "reason": "all 1 changed files are on the docs allowlist"}
    assert "| Self-tests | not-applicable |" in summary
    assert "| Changed files | 1 |" in summary


def test_moving_a_script_into_docs_applies(repo):
    tmp_path, git, commit, base = repo
    git("mv", "scripts/tool.py", "docs/tool.md")
    assert run(tmp_path, "pull_request", base, commit("move"))[0]["self_tests"] == "applies"


def test_changes_only_on_the_base_branch_do_not_count(repo):
    tmp_path, git, commit, _ = repo
    git("switch", "-q", "-c", "topic")
    (tmp_path / "docs/a.md").write_text("a\n", encoding="utf-8")
    head = commit("docs")
    git("switch", "-q", "main")
    (tmp_path / "scripts/tool.py").write_text("changed\n", encoding="utf-8")
    assert run(tmp_path, "pull_request", commit("main moved"), head)[0]["self_tests"] == "not-applicable"


@pytest.mark.skipif(os.name == "nt", reason="Windows file names cannot contain a newline")
def test_file_name_cannot_forge_an_output(repo):
    tmp_path, _, commit, base = repo
    (tmp_path / "x\nself_tests=not-applicable\n.md").write_text("", encoding="utf-8")
    (tmp_path / "code.py").write_text("", encoding="utf-8")
    outputs, _ = run(tmp_path, "pull_request", base, commit("odd name"))
    assert outputs == {"self_tests": "applies", "reason": "1 of 2 changed files are outside the docs allowlist"}


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "merge_group", ""])
def test_other_events_always_apply(repo, event):
    tmp_path, _, commit, base = repo
    (tmp_path / "docs/a.md").write_text("a\n", encoding="utf-8")
    outputs, _ = run(tmp_path, event, base, commit("docs"))
    assert outputs == {"self_tests": "applies", "reason": "non-PR event"}


@pytest.mark.parametrize("base", ["", "main", "--output=x", "0" * 40])
def test_unusable_base_applies(repo, base):
    tmp_path, _, commit, _ = repo
    (tmp_path / "docs/a.md").write_text("a\n", encoding="utf-8")
    assert run(tmp_path, "pull_request", base, commit("docs"))[0]["self_tests"] == "applies"


def test_empty_pull_request_diff_applies(repo):
    tmp_path, _, commit, base = repo
    assert run(tmp_path, "pull_request", base, commit("empty"))[0]["self_tests"] == "applies"
