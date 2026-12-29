"""Boundary tests for scripts/scan_policy.py, written against its mutation survivors (mutate_gate.py).

This module decides which findings an exception or a trusted inline skip may hide, so most cases here assert
that something is NOT approved. Messages, addresses and fingerprints are compared whole.
"""
import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import yaml

import scan_policy

FP_OTHER = "v1:" + "b" * 64


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def git(root, *args):
    identity = ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", "-C", str(root), *identity, *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def commit_all(root, message="commit"):
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def encodings(monkeypatch):
    """Record the codec of every Path.read_text call: the platform default is not UTF-8 everywhere."""
    seen = []
    real = Path.read_text

    def read_text(self, encoding=None, errors=None):
        seen.append((self.name, encoding and encoding.lower()))
        return real(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", read_text)
    return seen


# --- hcl_tokens ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("literal", [
    r'""',
    r'"a\"b"',
    r'"\""',
    r'"\\"',
    r'"\nX"',
    '"abcdef $${x}"',
    '"abcdef %%{x}"',
    '"${x}"',
    '"%{if a}b%{endif}"',
    '"${"}"}"',
    '"${ {a = 1} "}" }"',
    '"${ {a = {}} "}" }"',
    '"%{ if x == "}" }y"',
    '"${ /* } */ 1 }"',
    '"${ 1 # }\n }"',
])
def test_quoted_template_ends_after_its_closing_quote(literal):
    text = "x = " + literal + " tail \"q\""
    assert list(scan_policy.hcl_tokens(text)) == [
        (0, "x"), (2, "="), (4, literal), (5 + len(literal), "tail"), (10 + len(literal), '"q"')]


@pytest.mark.parametrize("heredoc", [
    "<<EOT\nx\nEOT",
    "<<EOT\nx\n  EOT",                           # an indented end also ends a plain heredoc
    "<<-EOT\n\tx\n\tEOT \u2003",
    "<<EOT\n EOTX\nx EOT\n${\"a\"}EOT\nEOT",
    "<<EOT\n${jsonencode({ a = \"}\" })}\nEOT",
    "<<EOT\n${<<X\n}\nX\n}\nEOT",
    "<<EOT\n$${ %%{ $x \"\nEOT",
])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_heredoc_ends_at_its_marker(heredoc, newline):
    text = ("x = " + heredoc + "\ny").replace("\n", newline)
    tokens = list(scan_policy.hcl_tokens(text))
    assert [token for _, token in tokens[-2:]] == [newline, "y"] and len(tokens) == 5
    assert tokens[2] == (4, heredoc.replace("\n", newline))


@pytest.mark.parametrize("text, message", [
    ('"abc', "Unterminated template"),
    ('"a\nb"', "Unterminated template"),
    ('"${ 1', "Unterminated template"),
    ("<<EOT\nx\nEOT", "Unterminated template"),   # the end marker needs a line break
    ("<<EOT x\nEOT\n", "Unsupported token"),
    ("/* x", "Unsupported token"),
    ("a ~} b", "Unsupported token"),
    ("a\rb", "A carriage return without a line feed is unsupported"),
    ('"${' * 200, "Template nesting is too deep"),
])
def test_unsupported_template_is_refused(text, message):
    with pytest.raises(ValueError) as refused:
        list(scan_policy.hcl_tokens(text))
    assert str(refused.value) == message


@pytest.mark.parametrize("text, message", [
    ('"${ <<EOT\nEOT\n}"', "Heredoc inside a template expression is unsupported"),
    ("<<EOT\n${a}\nEOT\n", "Template inside a heredoc is unsupported"),
    ("<<EOT\n  EOT\n", "Indented end of a plain heredoc is unsupported"),
])
def test_what_checkov_can_read_in_another_way_is_refused_for_its_skips(text, message):
    assert list(scan_policy.hcl_tokens(text))
    with pytest.raises(ValueError) as refused:
        list(scan_policy.hcl_tokens(text, strict=True))
    assert str(refused.value) == message


def test_a_comment_opener_in_a_nested_string_does_not_move_a_skip():
    source = ('resource "a" "one" {\n  x = "${upper("/*")}"\n}\n' + block('resource "a" "two"')
              + 'output "o" { value = "${upper("*/")}" }\n')
    assert scan_policy.terraform_inline_skips(source) == {"a.one": set(), "a.two": APPROVED}


# --- terraform_inline_skips ------------------------------------------------------------------------------------------

def block(header, body="  #checkov:skip=CKV_1:why\n"):
    return header + " {\n" + body + "}\n"


APPROVED = {("CKV_1", "why")}


@pytest.mark.parametrize("header, address", [
    ('resource "a" "b"', "a.b"),
    ('data "a" "b"', "data.a.b"),
    ('module "m"', "module.m"),
])
def test_definition_addresses(header, address):
    assert scan_policy.terraform_inline_skips(block(header)) == {address: APPROVED}


@pytest.mark.parametrize("header", ['other "a" "b"', 'provider "a"', 'resource "a"', 'module "a" "b"', "locals"])
def test_other_blocks_get_no_address(header):
    assert scan_policy.terraform_inline_skips(block(header)) == {}


@pytest.mark.parametrize("source", [
    block('resource "a" "b"', "  //checkov:skip=CKV_1:why\n"),
    "/* heading */\n" + block('resource "a" "b"'),
    block('resource "a" "b"', "  # an ordinary comment\n  #checkov:skip=CKV_1:why\n"),
    block('resource "a" "b"', "  count = var.n < 2 ? 1 : 0\n  #checkov:skip=CKV_1:why\n"),
    block('resource "a" "b"', "  x = <<EOT\nplain\nEOT\n  #checkov:skip=CKV_1:why\n"),
    block('resource "a" "b"', "  x = <<EOT\nplain\nEOT\n  #checkov:skip=CKV_1:why\n").replace("\n", "\r\n"),
])
def test_skip_is_found(source):
    assert scan_policy.terraform_inline_skips(source) == {"a.b": APPROVED}


def test_skip_without_a_reason_has_an_empty_reason():
    source = block('resource "a" "b"', "  #checkov:skip=CKV_1\n")
    assert scan_policy.terraform_inline_skips(source) == {"a.b": {("CKV_1", "")}}


@pytest.mark.parametrize("heredoc", ["<<EOT\n${x}\nEOT", "<<EOT\n%{ if x }\nEOT", "<<"])
def test_heredoc_with_a_template_voids_the_whole_file(heredoc):
    source = block('resource "a" "b"') + 'resource "c" "d" {\n  x = ' + heredoc + "\n}\n"
    modules = {"stale": "./x"}
    assert scan_policy.terraform_inline_skips(source, module_sources=modules) == {}
    assert modules == {}


@pytest.mark.parametrize("tail", ['resource "c" "d" {\n', 'x = {\n'])
def test_unbalanced_file_approves_nothing(tail):
    source = block('module "m"', '  source = "./x"\n') + block('resource "a" "b"') + tail
    assert scan_policy.terraform_inline_skips(source) == {}
    modules = {}
    assert scan_policy.terraform_inline_skips(source, module_sources=modules) == {}
    assert modules == {}


def test_duplicate_definitions_share_no_approval():
    assert scan_policy.terraform_inline_skips(block('resource "a" "b"') * 2) == {"a.b": None}


@pytest.mark.parametrize("body, expected", [
    ('  source = "./x"\n', "./x"),
    ('  source = "./x"\n  providers = {\n    source = "./y"\n  }\n', "./x"),
    ('  nested {\n    source = "./y"\n  }\n', None),
    ('  source = "./x"\n  source = "./y"\n', None),
    ('  source = "./x" = "./y"\n', "./x"),
    ('  = "./x"\n', None),
    ('  source = var.location\n', None),
])
def test_module_source(body, expected):
    modules = {}
    scan_policy.terraform_inline_skips(block('module "m"', body), module_sources=modules)
    assert modules == {"m": expected}


def test_source_in_a_resource_is_not_a_module_source():
    modules = {}
    scan_policy.terraform_inline_skips(block('resource "a" "b"', '  source = "./x"\n'), module_sources=modules)
    assert modules == {}


# --- local_inline_base, git_source_prefix ----------------------------------------------------------------------------

def test_base_is_the_remote_head_before_main(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, "a", "1")
    first = commit_all(tmp_path)
    write(tmp_path, "a", "2")
    second = commit_all(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/main", second)
    assert scan_policy.local_inline_base(tmp_path) == second
    git(tmp_path, "update-ref", "refs/remotes/origin/HEAD", first)
    assert scan_policy.local_inline_base(tmp_path) == first


@pytest.mark.skipif(os.name == "nt", reason="needs a path that is not valid UTF-8")
def test_unreadable_git_message_is_not_an_error(tmp_path):
    missing = os.path.join(os.fsencode(tmp_path), b"gone-\xff")
    assert scan_policy.local_inline_base(os.fsdecode(missing)) is None


# --- checkov_checks: resources in one directory ----------------------------------------------------------------------

def skipped(resource="a.b", file_path="/main.tf", **more):
    return dict(check_id="CKV_1", resource=resource, file_path=file_path, **more)


def pending(root, check, **options):
    return scan_policy.checkov_checks(dict(skipped_checks=[check]), root, **options)


def both(tmp_path, files):
    """The same files in the scanned tree and in the trusted checkout."""
    root, base = tmp_path / "root", tmp_path / "base"
    base.mkdir()
    root.mkdir()
    for name, text in files.items():
        write(root, name, text)
        write(base, name, text)
    return root, base


def test_no_results_is_no_findings(tmp_path):
    assert scan_policy.checkov_checks({}, tmp_path) == []


@pytest.mark.parametrize("resource, header", [
    ("a.b[0]", 'resource "a" "b"'),
    ('data.a.b["k"]', 'data "a" "b"'),
])
def test_instance_key_is_not_part_of_the_declaration(tmp_path, resource, header):
    root, base = both(tmp_path, {"main.tf": block(header)})
    assert pending(root, skipped(resource), policy_root=base) == []


def test_unrecognised_resource_name_stays_pending(tmp_path):
    root, base = both(tmp_path, {"main.tf": block('resource "a" "b"')})
    check = skipped("a.b.c.d")
    assert pending(root, check, policy_root=base) == [check]


def test_record_without_a_resource_stays_pending(tmp_path):
    root, base = both(tmp_path, {"main.tf": block('module "XXXX"', '  source = "./x"\n  #checkov:skip=CKV_1:why\n')})
    check = skipped()
    del check["resource"]
    assert pending(root, check, policy_root=base) == [check]


@pytest.mark.skipif(os.name == "nt", reason="creating links needs privileges")
@pytest.mark.parametrize("name", ["None", "XXXX"])
def test_record_without_a_file_stays_pending(tmp_path, name):
    root, base = both(tmp_path, {"main.tf": block('resource "a" "b"')})
    (root / name).symlink_to("main.tf")
    check = skipped()
    del check["file_path"]
    assert pending(root, check, policy_root=base) == [check]


def test_files_are_read_as_utf8(tmp_path, encodings):
    root, base = both(tmp_path, {"main.tf": block('resource "a" "b"')})
    assert pending(root, skipped(), policy_root=base) == []
    assert encodings == [("main.tf", "utf-8"), ("main.tf", "utf-8")]


def test_branch_called_none_is_not_a_base(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, "main.tf", block('resource "a" "b"'))
    commit_all(tmp_path)
    git(tmp_path, "branch", "None")
    check = skipped()
    assert pending(tmp_path, check) == [check]


# --- checkov_checks: module approvals --------------------------------------------------------------------------------

def call(name="db", source="./modules/db", extra=""):
    return f'module "{name}" {{\n  source = "{source}"\n{extra}}}\n'


CHILD = "modules/db/main.tf"
IN_CHILD = ("module.db.a.b", "/" + CHILD)


def module_tree(tmp_path, **more):
    return both(tmp_path, {"main.tf": call(), CHILD: block('resource "a" "b"'), **more})


def test_module_approval_needs_the_same_call(tmp_path, encodings):
    root, base = module_tree(tmp_path)
    assert pending(root, skipped(*IN_CHILD), policy_root=base) == []
    assert {codec for _, codec in encodings} == {"utf-8"}


def test_module_declared_twice_approves_nothing(tmp_path):
    root, base = module_tree(tmp_path, **{"other.tf": call()})
    check = skipped(*IN_CHILD)
    assert pending(root, check, policy_root=base) == [check]


def test_directory_named_like_a_terraform_file_in_the_base_is_ignored(tmp_path):
    root, base = module_tree(tmp_path)
    (base / "notes.tf").mkdir()
    assert pending(root, skipped(*IN_CHILD), policy_root=base) == []


@pytest.mark.skipif(os.name == "nt", reason="Windows does not allow these directory names everywhere")
@pytest.mark.parametrize("name", ["${x}", "%{x}"])
def test_templated_source_is_never_traversed(tmp_path, name):
    root, base = both(tmp_path, {"main.tf": call(source=f"./modules/{name}"),
                                 f"modules/{name}/main.tf": block('resource "a" "b"')})
    check = skipped("module.db.a.b", f"/modules/{name}/main.tf")
    assert pending(root, check, policy_root=base) == [check]


@pytest.mark.parametrize("assignment", ['source = 5', 'source = ""', "count = 1"])
def test_module_without_a_usable_source_approves_nothing(tmp_path, assignment):
    root, base = module_tree(tmp_path, **{"main.tf": block('module "db"', f"  {assignment}\n")})
    check = skipped(*IN_CHILD)
    assert pending(root, check, policy_root=base) == [check]


def test_source_with_unresolvable_scheme_approves_nothing(tmp_path):
    root, base = module_tree(tmp_path, **{"main.tf": call(source="git::https://example.test/db")})
    check = skipped(*IN_CHILD)
    assert pending(root, check, policy_root=base) == [check]


def test_call_block_with_a_template_directive_approves_nothing(tmp_path):
    body = '  source = "git::x%{ if true }y%{ endif }"\n  #checkov:skip=CKV_1:why\n'
    root, base = both(tmp_path, {"main.tf": block('module "db"', body)})
    check = skipped("db")
    assert pending(root, check, policy_root=base) == [check]


def test_unreadable_base_file_beside_a_nested_call_approves_nothing(tmp_path):
    inner = call("inner", "../inner", "  #checkov:skip=CKV_1:why\n")
    root, base = both(tmp_path, {"main.tf": call(), CHILD: inner, "modules/inner/main.tf": "# leaf\n"})
    check = skipped("module.db.inner", "/" + CHILD)
    assert pending(root, check, policy_root=base) == []
    (base / "modules/db/broken.tf").write_bytes(b"\xff\n")
    assert pending(root, check, policy_root=base) == [check]


def test_only_the_reported_caller_counts(tmp_path, encodings):
    root, base = both(tmp_path, {"prod/main.tf": call(source="../modules/db"),
                                 "dev/main.tf": call(source="../modules/db"), CHILD: block('resource "a" "b"')})
    assert pending(root, skipped(*IN_CHILD, caller_file_path="/prod/main.tf"), policy_root=base) == []
    assert {codec for _, codec in encodings} == {"utf-8"}


def test_caller_must_be_a_terraform_file(tmp_path):
    root, base = module_tree(tmp_path, **{"calls.txt": call()})
    check = skipped(*IN_CHILD, caller_file_path="/calls.txt")
    assert pending(root, check, policy_root=base) == [check]


def test_each_caller_file_is_read_for_itself(tmp_path):
    root, base = both(tmp_path, {"one.tf": call("one", "./one"), "two.tf": call("two", "./two"),
                                 "one/main.tf": block('resource "a" "b"'), "two/main.tf": block('resource "a" "b"')})
    checks = [skipped(f"module.{name}.a.b", f"/{name}/main.tf", caller_file_path=f"/{name}.tf")
              for name in ("one", "two")]
    assert scan_policy.checkov_checks(dict(skipped_checks=checks), root, policy_root=base) == []


def test_caller_path_is_relative_to_the_scanned_directory(tmp_path):
    root, base = both(tmp_path, {"infra/main.tf": call(), "infra/" + CHILD: block('resource "a" "b"')})
    check = skipped(*IN_CHILD, caller_file_path="/main.tf")
    assert pending(root, check, policy_root=base, scan_directory="infra") == []


@pytest.mark.parametrize("other", [
    b"\xff\n",  # unreadable
    b"# no such call\n",
    b'module "app" {\n  source = "./app"\n}\n',  # a chain that ends outside the reported caller
])
def test_a_root_that_cannot_match_does_not_stop_the_search(tmp_path, other):
    """Roots are a set, so the order is set here: the one that cannot match comes first."""
    write(tmp_path, "good/main.tf", call("app", "./app"))
    caller = write(tmp_path, "good/app/main.tf", call("db", "./db"))
    child = write(tmp_path, "good/app/db/main.tf", block('resource "a" "b"'))
    write(tmp_path, "other/app/main.tf", call("db", "./db"))
    (tmp_path / "other/main.tf").write_bytes(other)
    root = tmp_path.resolve()

    def list_trusted(directory):
        return [path.relative_to(root).as_posix() for path in directory.glob("*.tf")]

    def read_trusted(relative):
        return (root / relative).read_text(encoding="utf-8")

    cache = {"roots": [root / "other", root / "good"]}
    assert scan_policy.module_resource_address("module.app.module.db.a.b", child.resolve(), root, ".", read_trusted,
                                               list_trusted, cache, caller_file=caller.resolve()) == "a.b"


# --- checkov_checks: trusted base read from git objects --------------------------------------------------------------

def repository(tmp_path, files):
    git(tmp_path, "init", "-q")
    for name, text in files.items():
        write(tmp_path, name, text)
    return commit_all(tmp_path)


@pytest.mark.parametrize("calls_file, approved", [("a.tf", True), (".tf", False)])
def test_git_backend_lists_named_terraform_files(tmp_path, calls_file, approved):
    base = repository(tmp_path, {calls_file: call(), CHILD: block('resource "a" "b"')})
    check = skipped(*IN_CHILD)
    assert pending(tmp_path, check, base_commit=base) == ([] if approved else [check])


@pytest.mark.parametrize("exit_code, approved", [(0, True), (128, False)])
def test_git_backend_distrusts_a_listing_that_failed_part_way(tmp_path, monkeypatch, exit_code, approved):
    base = repository(tmp_path, {"main.tf": call(), "other.tf": call(), CHILD: block('resource "a" "b"')})
    (tmp_path / "other.tf").unlink()  # the base declares the call twice, the scanned tree once
    real = subprocess.run

    def run(command, **options):
        if "ls-tree" not in command:
            return real(command, **options)
        listed = real(command, **options).stdout.replace(b"other.tf\0", b"")
        if options.get("check") and exit_code:
            raise subprocess.CalledProcessError(exit_code, command, output=listed)
        return subprocess.CompletedProcess(command, exit_code, stdout=listed, stderr=b"")

    monkeypatch.setattr(scan_policy.subprocess, "run", run)
    check = skipped(*IN_CHILD)
    assert pending(tmp_path, check, base_commit=base) == ([] if approved else [check])


def test_git_backend_keeps_a_directory_name_ending_in_x(tmp_path):
    inner = call("inner", "../leaf", "  #checkov:skip=CKV_1:why\n")
    base = repository(tmp_path, {"main.tf": call(source="./modX"), "modX/main.tf": inner,
                                 "leaf/main.tf": "# leaf\n"})
    assert pending(tmp_path, skipped("module.db.inner", "/modX/main.tf"), base_commit=base) == []


def test_module_without_any_base_stays_pending(tmp_path):
    repository(tmp_path, {"main.tf": call(), CHILD: block('resource "a" "b"')})
    check = skipped(*IN_CHILD)
    assert pending(tmp_path, check) == [check]


def test_unknown_base_commit_approves_nothing(tmp_path):
    repository(tmp_path, {"main.tf": call(), CHILD: block('resource "a" "b"')})
    check = skipped(*IN_CHILD)
    assert pending(tmp_path, check, base_commit="0" * 40) == [check]


def test_base_commit_outside_a_repository_approves_nothing(tmp_path):
    root, _ = module_tree(tmp_path)
    check = skipped(*IN_CHILD)
    assert pending(root, check, base_commit="0" * 40) == [check]


# --- scanner_path, source_path ---------------------------------------------------------------------------------------

@pytest.fixture
def windows_names(monkeypatch):
    monkeypatch.setattr(scan_policy, "os", SimpleNamespace(name="nt"))


def test_scanner_path_defaults_to_the_working_directory(tmp_path, monkeypatch):
    write(tmp_path, "main.tf", "")
    monkeypatch.chdir(tmp_path)
    assert scan_policy.scanner_path(str(tmp_path.resolve() / "main.tf"), "trivy") == "main.tf"
    assert scan_policy.scanner_path("main.tf", "trivy", tmp_path) == "main.tf"


@pytest.mark.parametrize("directory", ["infra", "XX.XX"])
def test_scanner_path_is_joined_to_any_scan_directory(tmp_path, directory):
    assert scan_policy.scanner_path("main.tf", "trivy", tmp_path, directory) == directory + "/main.tf"


def test_scanner_path_strips_the_container_workspace(tmp_path):
    assert scan_policy.scanner_path("/github/workspace/a/main.tf", "trivy", tmp_path) == "a/main.tf"


def test_checkov_leading_slash_means_the_scanned_directory(tmp_path):
    write(tmp_path, "infra/Xmain.tf", "")
    assert scan_policy.scanner_path("/Xmain.tf", "checkov", tmp_path, "infra") == "infra/Xmain.tf"


def test_scanner_path_reads_backslashes_on_windows(tmp_path, windows_names):
    assert scan_policy.scanner_path("a\\main.tf", "trivy", tmp_path) == "a/main.tf"


@pytest.mark.skipif(os.name == "nt", reason="a backslash is a separator there")
def test_backslash_is_an_ordinary_character_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(scan_policy, "os", SimpleNamespace(name="posix"))
    assert scan_policy.scanner_path("a\\main.tf", "trivy", tmp_path) == "a\\main.tf"


def relative(finding, root):
    return scan_policy.source_path(finding, root)[1]


def test_source_path_falls_back_to_file_path(tmp_path):
    assert relative(dict(file_path="a/main.tf"), tmp_path) == "a/main.tf"
    assert relative(dict(file="b.tf", file_path="a.tf"), tmp_path) == "b.tf"
    assert relative({}, tmp_path) == "."


def test_source_path_reads_backslashes_on_windows(tmp_path, windows_names):
    assert relative(dict(file="a\\main.tf"), tmp_path) == "a/main.tf"


def test_only_checkov_paths_lose_a_leading_slash(tmp_path):
    write(tmp_path, "Xmain.tf", "")
    assert relative(dict(tool="checkov", file="/Xmain.tf"), tmp_path) == "Xmain.tf"
    assert relative(dict(tool="checkov", file=str(tmp_path / "Xmain.tf")), tmp_path) == "Xmain.tf"
    with pytest.raises(ValueError):
        relative(dict(tool="trivy", file="/nowhere/main.tf"), tmp_path)


# --- occurrence_fingerprint ------------------------------------------------------------------------------------------

def finding(**changes):
    return dict(dict(tool="checkov", rule_id="CKV_1", file="main.tf", line=2, severity="HIGH"), **changes)


def expected_fingerprint(content, **changes):
    identity = dict(tool="checkov", rule_id="CKV_1", file="main.tf", resource="", line=2, end_line=2,
                    content_sha256=hashlib.sha256(content).hexdigest())
    identity.update(changes)
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"))  # ASCII escapes are the default
    return "v1:" + hashlib.sha256(encoded.encode()).hexdigest()


@pytest.mark.parametrize("changes, identity", [
    ({}, {}),
    (dict(end_line=5), dict(end_line=5)),
    (dict(resource="caf\u00e9"), dict(resource="caf\u00e9")),
])
def test_fingerprint_value(tmp_path, changes, identity):
    (tmp_path / "main.tf").write_bytes(b"a\r\nb\r\n")
    assert scan_policy.occurrence_fingerprint(finding(**changes), tmp_path) == expected_fingerprint(b"a\nb\n",
                                                                                                  **identity)


def test_fingerprint_root_defaults_to_the_working_directory(tmp_path, monkeypatch):
    write(tmp_path, "main.tf", "")
    monkeypatch.chdir(tmp_path)
    assert scan_policy.occurrence_fingerprint(finding()) == expected_fingerprint(b"")


@pytest.mark.parametrize("missing", ["line", "rule_id", "tool"])
def test_incomplete_finding_has_no_fingerprint(tmp_path, missing):
    write(tmp_path, "main.tf", "")
    incomplete = finding()
    del incomplete[missing]
    assert scan_policy.occurrence_fingerprint(incomplete, tmp_path) is None
    assert scan_policy.occurrence_fingerprint(finding(line=0), tmp_path) is None


# --- suppression_file, load_suppression_entries, baseline_keys -------------------------------------------------------

@pytest.mark.parametrize("config, name", [
    (None, ".scan-suppressions.yaml"),
    ("other: 1\n", ".scan-suppressions.yaml"),
    ("suppressions:\n", ".scan-suppressions.yaml"),
    ("suppressions: {}\n", ".scan-suppressions.yaml"),
    ("suppressions: {file: x/list.yaml}\n", "x/list.yaml"),
])
def test_suppression_file_location(tmp_path, config, name):
    if config is not None:
        write(tmp_path, "scan-config.yaml", config)
    assert scan_policy.suppression_file(tmp_path) == tmp_path.resolve() / name


def test_suppression_config_is_read_as_utf8(tmp_path, encodings):
    write(tmp_path, "scan-config.yaml", "{}")
    scan_policy.suppression_file(tmp_path)
    assert encodings == [("scan-config.yaml", "utf-8")]


@pytest.mark.parametrize("config, message", [
    ("- a\n", "scan-config.yaml must be a mapping"),
    ("suppressions: [a]\n", "suppressions must be a mapping"),
    ("suppressions: {file: 5}\n", "suppressions.file must be a non-empty path string"),
    ("suppressions: {file: ' '}\n", "suppressions.file must be a non-empty path string"),
])
def test_suppression_config_errors(tmp_path, config, message):
    write(tmp_path, "scan-config.yaml", config)
    with pytest.raises(ValueError) as refused:
        scan_policy.suppression_file(tmp_path)
    assert str(refused.value) == message


def entry(**changes):
    values = dict(rule_id="CKV_1", tool="checkov", reason="Reviewed test fixture", owner="owner@example.com",
                  approved_by="approver@example.com", severity="HIGH", approved_date=str(date.today()),
                  expires_date=str(date.today() + timedelta(days=30)), fingerprint=FP_OTHER)
    values.update(changes)
    return {key: value for key, value in values.items() if value is not None}


def registry(root, *entries, version="2.0"):
    data = {"schema_version": version}
    for item in entries:
        data.setdefault(item["tool"] + "_suppressions", []).append(item)
    return write(root, ".scan-suppressions.yaml", yaml.safe_dump(data))


def test_expired_entry_is_an_error_not_a_warning(tmp_path):
    path = registry(tmp_path, entry(rule_id="CKV_AWS_1", approved_date=str(date.today() - timedelta(days=40)),
                                    expires_date=str(date.today() - timedelta(days=1))))
    with pytest.raises(ValueError, match="EXPIRED on"):
        scan_policy.load_suppression_entries(path)


def test_registry_errors_are_all_reported(tmp_path):
    path = registry(tmp_path, entry(rule_id="CKV_AWS_1", fingerprint="x"), version="9")
    with pytest.raises(ValueError) as refused:
        scan_policy.load_suppression_entries(path)
    assert str(refused.value) == ("Invalid suppression registry: 'schema_version' must be '2.0', got '9'; "
                                  "checkov_suppressions[0] requires a v1 occurrence fingerprint")


def test_registry_is_read_as_utf8(tmp_path, encodings):
    scan_policy.load_suppression_entries(registry(tmp_path, entry(rule_id="CKV_AWS_1")))
    assert (".scan-suppressions.yaml", "utf-8") in encodings


def baseline(root, *keys, version="2.0", field="fingerprint"):
    return write(root, ".scan-baseline/baseline.json",
                 json.dumps(dict(schema_version=version, entries=[{field: key} for key in keys])))


def test_baseline_counts_every_occurrence(tmp_path):
    assert scan_policy.baseline_keys(baseline(tmp_path, FP_OTHER, FP_OTHER)) == {FP_OTHER: 2}


def test_legacy_baseline_needs_opt_in(tmp_path):
    path = baseline(tmp_path, "old", version="1.0", field="hash")
    with pytest.raises(ValueError) as refused:
        scan_policy.baseline_keys(path)
    assert str(refused.value) == "Baseline schema 2.0 required; regenerate the baseline"
    assert scan_policy.baseline_keys(path, allow_legacy=True) == {"old": 1}


@pytest.mark.parametrize("text, message", [
    ("[]", "Invalid baseline report"),
    ('{"schema_version": "2.0", "entries": {}}', "Invalid baseline report"),
    ('{"schema_version": "2.0", "entries": [{"fingerprint": 5}]}', "Invalid baseline occurrence fingerprint"),
    ('{"schema_version": "2.0", "entries": [{"fingerprint": "v1:x"}]}', "Invalid baseline occurrence fingerprint"),
])
def test_baseline_errors(tmp_path, text, message):
    with pytest.raises(ValueError) as refused:
        scan_policy.baseline_keys(write(tmp_path, "baseline.json", text))
    assert str(refused.value) == message


def test_baseline_is_read_as_utf8(tmp_path, encodings):
    scan_policy.baseline_keys(baseline(tmp_path))
    assert encodings == [("baseline.json", "utf-8")]


# --- apply_exceptions ------------------------------------------------------------------------------------------------

@pytest.fixture
def source(tmp_path):
    write(tmp_path, "main.tf", "a\n")
    return tmp_path


def own(**changes):
    return expected_fingerprint(b"a\n", **changes)


def suppressed(root, findings, **options):
    scan_policy.apply_exceptions(findings, root, root, baseline=False, **options)
    return [item["suppressed"] for item in findings]


def test_match_records_the_reason(source):
    registry(source, entry(rule_id="CKV_AWS_1", fingerprint=own(rule_id="CKV_AWS_1")))
    findings = [finding(rule_id="CKV_AWS_1")]
    assert suppressed(source, findings) == [True]
    assert findings[0]["suppression_reason"] == "Reviewed test fixture"


@pytest.mark.parametrize("changes", [
    dict(rule_id="CKV_AWS_2"),
    dict(fingerprint=FP_OTHER),
    dict(severity="MEDIUM", approved_by=""),
    dict(file_pattern="other/*"),
])
def test_entry_that_must_not_match(source, changes):
    values = dict(rule_id="CKV_AWS_1", fingerprint=own(rule_id="CKV_AWS_1"))
    values.update(changes)
    registry(source, entry(**values))
    assert suppressed(source, [finding(rule_id="CKV_AWS_1")]) == [False]


def test_entry_for_another_tool_must_not_match(source):
    registry(source, entry(tool="trivy", rule_id="AVD-AWS-1", fingerprint=own(rule_id="AVD-AWS-1")))
    assert suppressed(source, [finding(rule_id="AVD-AWS-1")]) == [False]


@pytest.mark.parametrize("first", [
    dict(rule_id="CKV_AWS_2"),
    dict(severity="MEDIUM", approved_by=""),
    dict(file_pattern="other/*"),
], ids=["other-rule", "unapproved", "other-path"])
def test_search_continues_past_an_entry_that_does_not_apply(source, first):
    rejected = dict(rule_id="CKV_AWS_1", fingerprint=FP_OTHER)  # a registry refuses two equal fingerprints
    rejected.update(first)
    good = entry(rule_id="CKV_AWS_1", fingerprint=own(rule_id="CKV_AWS_1"), file_pattern="*.tf")
    registry(source, entry(**rejected), good)
    assert suppressed(source, [finding(rule_id="CKV_AWS_1")]) == [True]


def legacy_entry(**changes):
    values = entry(rule_id="CKV_AWS_1", fingerprint=None)
    values.update(changes)
    return values


def test_search_continues_past_an_unresolvable_path(source):
    scoped = legacy_entry(file_pattern="*", fingerprint=FP_OTHER, reason="Path scoped entry")
    registry(source, scoped, legacy_entry(), version="1.0")
    findings = [finding(rule_id="CKV_AWS_1", file="../outside.tf")]
    assert suppressed(source, findings, allow_legacy=True) == [True]
    assert findings[0]["suppression_reason"] == "Reviewed test fixture"


def test_legacy_entry_needs_opt_in(source):
    registry(source, legacy_entry(), version="1.0")
    with pytest.raises(ValueError):
        suppressed(source, [finding(rule_id="CKV_AWS_1")])
    assert suppressed(source, [finding(rule_id="CKV_AWS_1")], allow_legacy=True) == [True]


def test_opting_in_to_legacy_does_not_loosen_a_fingerprinted_entry(source):
    registry(source, entry(rule_id="CKV_AWS_1"), version="1.0")
    assert suppressed(source, [finding(rule_id="CKV_AWS_1")], allow_legacy=True) == [False]


def test_disabled_sources_are_not_read(source):
    write(source, ".scan-suppressions.yaml", "not: valid\n")
    write(source, ".scan-baseline/baseline.json", "not json")
    findings = [finding()]
    scan_policy.apply_exceptions(findings, source, source, suppressions=False, baseline=False)
    assert (findings[0]["suppressed"], findings[0]["baseline"]) == (False, False)


def baselined(root, findings, **options):
    scan_policy.apply_exceptions(findings, root, root, suppressions=False, **options)
    return [item["baseline"] for item in findings]


def test_two_recorded_occurrences_cover_two_findings(source):
    baseline(source, own(), own())
    assert baselined(source, [finding(), finding(), finding()]) == [True, True, False]


def legacy_hash(path):
    return hashlib.sha256(f"CKV_1|{path}".encode()).hexdigest()


@pytest.mark.parametrize("changes", [{}, dict(reported_file="/unrecorded.tf")])
def test_legacy_baseline_falls_back_to_the_repository_path(source, changes):
    baseline(source, legacy_hash("main.tf"), version="1.0", field="hash")
    assert baselined(source, [finding(**changes)], allow_legacy=True) == [True]


def test_exact_key_is_used_before_the_legacy_path(source):
    baseline(source, own(), legacy_hash("main.tf"), version="1.0", field="hash")
    findings = [finding(), finding(line=1)]
    assert baselined(source, findings, allow_legacy=True) == [True, True]
