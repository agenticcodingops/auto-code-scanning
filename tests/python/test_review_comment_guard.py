"""The review comment guard embedded in .github/workflows/claude-code-review.yml.

The review plugin's own frontmatter approves `gh pr comment` with any arguments, and the CLI honours that
grant in a non-interactive run, so the allow rules in the workflow do not bound that command. A PreToolUse
hook does. The hook script is written into the workflow as a heredoc, because the checkout the job runs in is
the pull request's head and must not supply code that gates the review.

These tests extract that heredoc, so the guard that ships is the guard that is tested. They run it the way the
CLI does (JSON on stdin, exit status 0 or 2) and, on Linux, check the property that matters against real bash:
every command the guard accepts must run as exactly one `gh` call with the arguments a POSIX shell parser
predicts. Two earlier versions failed that property (a backslash inside double quotes, and an unquoted `#`
that hid an opening quote), and a regex over shell text is easy to get wrong the same way again.

The other scripts of the job are tested the same way, with a stand-in for `gh`: the step that finds the head to
review, the step that saves its diff, and the last step, which fails the job when no full review was posted.

Standard library only, so it runs under pytest and under `python -m unittest discover`.
"""
import atexit
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path


def _find_workflow():
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / ".github" / "workflows" / "claude-code-review.yml"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("claude-code-review.yml not found above " + str(here))


WORKFLOW = _find_workflow()
TEXT = WORKFLOW.read_text(encoding="utf-8").replace("\r\n", "\n")
IS_LINUX = sys.platform.startswith("linux")

# The commit under review and its merge base, as the workflow passes them to the guard.
HEAD, MERGE_BASE = "a1" * 20, "b2" * 20
HEADER = "Reviewed head: " + HEAD + "\nMerge base: " + MERGE_BASE + "\n"


def make_workspace(text=HEADER + "\nNo issues found.\n"):
    """A real directory for a review's workspace, holding a summary the guard accepts."""
    ws = os.path.realpath(tempfile.mkdtemp(prefix="review-ws-"))
    atexit.register(shutil.rmtree, ws, True)
    with open(os.path.join(ws, ".review-summary.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return Path(ws).as_posix()


# The guard reads the summary before it allows a comment, so the workspace of the tables below is a real directory.
PR, REPO, WS = "48", "o/r", make_workspace()
SUMMARY = WS + "/.review-summary.md"
INLINE = "mcp__github_inline_comment__create_inline_comment"
BS = chr(92)  # a backslash, built here so no editor or shell layer can halve it


def extract_guard(text):
    match = re.search(r"<<'GUARD'\n(.*?)\n( +)GUARD\n", text, re.S)
    if not match:
        raise AssertionError("the GUARD heredoc was not found in the workflow")
    indent = match.group(2)
    lines = match.group(1).split("\n")
    return "\n".join(line[len(indent):] if line.startswith(indent) else line for line in lines) + "\n"


def indent_of(line):
    return len(line) - len(line.lstrip())


def review_block(key):
    """A multi-line input of the review step."""
    return input_block(key, "Run Claude Code Review", TEXT)


def input_block(key, name, text):
    """The text of a multi-line input (`key: |`) in the `with:` mapping of the named step, de-indented.

    This is what the action actually receives. The key must be a direct child of that step's `with:`: the same key
    under `env:`, in another step, or in a comment is not an input of the action and does not count."""
    step = step_text(name, text).split("\n")
    with_line = next(i for i, line in enumerate(step) if re.match(r"\s+with:\s*$", line))
    mapping = []
    for line in step[with_line + 1:]:
        if line.strip() and indent_of(line) <= indent_of(step[with_line]):
            break
        mapping.append(line)
    key_indent = min(indent_of(line) for line in mapping if line.strip() and not line.strip().startswith("#"))
    start = next(i for i, line in enumerate(mapping)
                 if indent_of(line) == key_indent and re.match(r"\s+" + re.escape(key) + r":\s*[|>][-+]?\s*$", line))
    body = []
    for line in mapping[start + 1:]:
        if line.strip() and indent_of(line) <= key_indent:
            break
        body.append(line)
    return textwrap.dedent("\n".join(body))


def review_settings():
    """The review step's `settings` input, parsed: the JSON the action writes into the user settings."""
    # The workflow expressions are left as written: inside the JSON strings they are plain text, and the tests
    # compare them exactly so the guard cannot be wired to the wrong pull request, repository or path.
    return json.loads(review_block("settings"))


def review_arguments():
    """The review step's `claude_args`, one argument per line, as the action splits them. A comment is not an argument."""
    return [line.strip() for line in review_block("claude_args").split("\n") if line.strip() and not line.strip().startswith("#")]


def step_text(name, text=TEXT):
    """The text of one workflow step, from its `- name:` line to the next step."""
    start = text.index("- name: " + name)
    end = text.find("\n      - name:", start + 1)
    return text[start:end if end != -1 else len(text)]


def step_run_block(name):
    """The shell script of a `run: |` step, de-indented the way the runner does."""
    lines = step_text(name).split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(r"\s+run:\s*\|\s*$", line))
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return textwrap.dedent("\n".join(body)) + "\n"


# The step that removes links and the CLI's project configuration from the checkout before the review starts.
DATA_ONLY_STEP = "Remove links and agent configuration from the checkout"

# What the hook runs. The pull request number, repository and workspace are the ones of the run being reviewed.
EXPECTED_HOOK_COMMAND = (
    "node '${{ runner.temp }}/review-comment-guard.js' ${{ github.event.pull_request.number }} "
    "${{ github.repository }} '${{ github.workspace }}' "
    "${{ steps.head.outputs.sha }} ${{ steps.head.outputs.merge_base }} || exit 2"
)


class GuardTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The guard runs on the Linux runner with node, and the differential needs a POSIX shell. On Linux a
        # missing tool is a failure, so CI cannot go green by skipping; elsewhere these tests skip.
        cls.bash = shutil.which("bash")  # the full path: on Windows a bare "bash" can resolve to WSL's
        if shutil.which("node") is None or cls.bash is None:
            if IS_LINUX:
                raise AssertionError("node and bash are required (the workflow runs the guard with node)")
            raise unittest.SkipTest("needs node and a POSIX bash")
        cls.tmp = tempfile.mkdtemp(prefix="review-guard-")
        # Run the workflow's own guard-writing step, as the runner does, with a temporary RUNNER_TEMP, and test the
        # file it produces at the path the hook invokes. Writing the extracted script to a name of the test's
        # choosing would not notice a step that installs it somewhere the hook does not look, which blocks every
        # tool call and leaves the review unable to do any work.
        runner_temp = os.path.join(cls.tmp, "runner-temp")
        os.makedirs(runner_temp)
        script = os.path.join(cls.tmp, "write-guard.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(step_run_block("Write the review comment guard"))
        done = subprocess.run(
            # -e as the runner runs a step with no shell set (bash -e {0}): a failing command stops the step, so a
            # setup command that breaks before the final syntax check cannot pass here and fail there.
            [cls.bash, "-e", script], env={**os.environ, "RUNNER_TEMP": Path(runner_temp).as_posix()},
            capture_output=True, text=True, timeout=60, check=False,
        )
        if done.returncode != 0:
            raise AssertionError("the guard-writing step failed: " + done.stderr[-400:])
        # The hook command names the script as <runner temp>/<name>; that is the file that must now exist.
        name = re.search(r"\{\{ runner\.temp \}\}/([\w.-]+)'", EXPECTED_HOOK_COMMAND).group(1)
        cls.guard = os.path.join(runner_temp, name)
        if not os.path.isfile(cls.guard):
            raise AssertionError("the guard-writing step did not create the file the hook invokes: " + name)
        cls.agent_log = os.path.join(runner_temp, "review-agents.log")
        cls.set_agents(4)

    @classmethod
    def set_agents(cls, count):
        """Start from a run whose main model has started this many review agents."""
        with open(cls.agent_log, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join("toolu_" + str(n) + "\n" for n in range(count)))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_guard(self, tool, tool_input, context=(PR, REPO, WS), env=None, **fields):
        event = json.dumps({"tool_name": tool, "tool_input": tool_input, **fields})
        done = subprocess.run(
            ["node", self.guard, *context, HEAD, MERGE_BASE], input=event, capture_output=True, text=True, timeout=30, check=False,
            env=None if env is None else {**os.environ, **env},
        )
        return done.returncode, done.stderr

    def verdict(self, tool, tool_input, context=(PR, REPO, WS), env=None):
        code, _ = self.run_guard(tool, tool_input, context, env)
        self.assertIn(code, (0, 2), "the guard must exit 0 (allow) or 2 (block)")
        return "allow" if code == 0 else "block"


class WorkflowWiringTests(unittest.TestCase):
    def test_the_guard_is_valid_javascript(self):
        if shutil.which("node") is None:
            self.skipTest("node not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "guard.js")
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(extract_guard(TEXT))
            done = subprocess.run(["node", "--check", path], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)

    def hook_entry(self):
        settings = review_settings()
        # PreToolUse runs before the call. A PostToolUse hook would run the guard after the command had run.
        self.assertEqual(set(settings.get("hooks", {})), {"PreToolUse"}, "the guard must be a PreToolUse hook")
        entries = settings["hooks"]["PreToolUse"]
        self.assertEqual(len(entries), 1, "expected exactly one PreToolUse entry")
        return entries[0]

    def test_the_hook_sees_every_tool(self):
        # Shell tools other than Bash (Monitor, PowerShell) reach a hook under a name that depends on the CLI
        # version, and a tool added later would not be on any list. The guard blocks what it does not know.
        self.assertEqual(self.hook_entry()["matcher"], "*")

    def test_inline_comments_are_posted_during_the_run(self):
        # By default the action holds them and posts them after the run, where a comment that GitHub refuses is only logged.
        self.assertEqual(re.findall(r"(?m)^ +classify_inline_comments: (\S+)", TEXT), ['"false"'])
        self.assertRegex(TEXT, r"if that fails too, write the whole\s+finding in the summary comment")

    def test_the_matcher_and_the_guard_command_are_on_the_same_entry(self):
        entry = self.hook_entry()
        self.assertEqual(set(entry), {"matcher", "hooks"})
        hooks = entry["hooks"]
        self.assertEqual(len(hooks), 1)
        # Only these fields. A hook that runs in the background ("async", "asyncRewake") cannot block a tool call,
        # so the guard would stop enforcing anything; any field not named here is refused.
        self.assertEqual(set(hooks[0]), {"type", "command", "timeout"})
        self.assertEqual(hooks[0]["type"], "command")
        self.assertEqual(hooks[0]["command"], EXPECTED_HOOK_COMMAND)

    def test_settings_from_the_checkout_cannot_turn_the_hook_off(self):
        # A pull request can add a project settings file with {"disableAllHooks": true}; measured on CLI 2.1.316, a
        # project setting like that stopped a loaded hook. The action loads user, project and local settings
        # unless told otherwise, and the hook is installed in the user settings. The argument must be one of the
        # arguments the action receives (claude_args), not a line of text somewhere else in the file.
        self.assertIn("--setting-sources user", review_arguments())
        self.assertEqual([a for a in review_arguments() if a.startswith("--setting-sources")], ["--setting-sources user"])

    def test_the_review_states_the_permission_mode_the_guard_was_measured_in(self):
        # From action v1.0.276 a run with a prompt starts in auto mode, and the last mode given wins, so exactly one
        # mode is allowed and it must be the default mode the guard was measured in.
        self.assertEqual([a for a in review_arguments() if "--permission-mode" in a], ["--permission-mode default"])

    def test_the_mention_workflow_states_accept_edits(self):
        # The action appends the step's claude_args input after its own flags, so that input decides the mode. Read
        # it from the step's `with:` mapping: the same text under `env:` or in a comment would not reach the action.
        text = (WORKFLOW.parent / "claude.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        arguments = [line.strip() for line in input_block("claude_args", "Run Claude Code", text).split("\n")
                     if line.strip() and not line.strip().startswith("#")]
        self.assertEqual([a for a in arguments if "--permission-mode" in a], ["--permission-mode acceptEdits"])

    def test_nothing_in_the_settings_can_switch_hooks_off(self):
        # The settings the workflow itself writes are the user settings, so --setting-sources user does not protect
        # against a switch placed in them. Only these two keys are allowed at the root, and the environment may
        # carry only the one variable the workflow documents.
        settings = review_settings()
        self.assertLessEqual(set(settings), {"env", "hooks"}, "an unexpected settings key (for example disableAllHooks)")
        self.assertLessEqual(set(settings.get("env", {})), {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"})

    def test_the_hook_fails_closed(self):
        hook = self.hook_entry()["hooks"][0]
        self.assertTrue(hook["command"].endswith("|| exit 2"), "a crash or a missing node must block")
        watchdog = re.search(r"setTimeout\([^;]*?,\s*(\d+)\)", extract_guard(TEXT))
        self.assertIsNotNone(watchdog, "the guard has no watchdog")
        self.assertLess(int(watchdog.group(1)), int(hook["timeout"]) * 1000, "the watchdog must fire before the hook times out")

    def test_the_guard_step_comes_before_the_review_step(self):
        self.assertLess(TEXT.index("Write the review comment guard"), TEXT.index("id: claude-review"))

    def test_the_steps_run_in_the_order_that_protects_the_review(self):
        # The checkout can bring in a link at the summary path, so the cleanup must come after it; the guard must be
        # in place, and the cleanup done, before the review starts.
        order = [TEXT.index("- name: Checkout repository"), TEXT.index("- name: Clear the review summary path"),
                 TEXT.index("- name: " + DATA_ONLY_STEP),
                 TEXT.index("- name: Write the review comment guard"), TEXT.index("id: claude-review")]
        self.assertEqual(order, sorted(order), "expected checkout, cleanups, guard, then review")

    def test_the_review_cannot_write_anywhere_but_the_summary(self):
        # A bare Write allows every use of the tool, and a Write(path) rule is never matched.
        arguments = review_arguments()
        allowed = [a for a in arguments if a.startswith("--allowedTools")]
        denied = [a for a in arguments if a.startswith("--disallowedTools")]
        self.assertTrue(all(not re.search(r'(?<![A-Za-z(])Write[,"]', a) for a in allowed), "a bare Write allow")
        self.assertTrue(all("Write(" not in a for a in arguments), "a Write(path) rule is never matched; use Edit(path)")
        self.assertEqual(len(denied), 1)
        self.assertIn("Edit(/${{ runner.temp }}/**)", denied[0])
        self.assertIn("Edit(~/.claude/**)", denied[0])
        # Reads inside the working directory need no approval, and the action's token sits in .git/config, so this
        # deny is what keeps the review from copying it into the summary it is allowed to post.
        self.assertIn("Read(./.git/**)", denied[0])

    def test_the_protecting_steps_cannot_be_skipped(self):
        # A step with a condition or continue-on-error can be skipped or fail without stopping the job.
        for name in ("Clear the review summary path", DATA_ONLY_STEP, "Write the review comment guard"):
            self.assertIsNone(re.search(r"(?m)^\s+(if|continue-on-error):", step_text(name)), name + " must always run")

    def test_the_summary_path_is_cleared_before_the_review(self):
        self.assertIn('rm -rf -- "$GITHUB_WORKSPACE/.review-summary.md"', step_text("Clear the review summary path"))
        self.assertLess(TEXT.index("Clear the review summary path"), TEXT.index("Write the review comment guard"))

    def test_the_action_is_pinned_to_a_commit(self):
        match = re.search(r"uses:\s*anthropics/claude-code-action@(\S+)", TEXT)
        self.assertIsNotNone(match)
        self.assertRegex(match.group(1), r"^[0-9a-f]{40}$", "a tag can be moved; pin the action to a commit")


# [expected, tool, argument]  expected: "allow" or "block"
BASH = "Bash"
CASES = [
    # the three exact comment forms
    ["allow", BASH, "gh pr comment 48 --repo o/r --body-file " + SUMMARY],
    ["allow", BASH, "gh pr comment 48 --body-file " + SUMMARY],
    ["allow", BASH, "gh pr comment https://github.com/o/r/pull/48 --body-file " + SUMMARY],
    # other comment commands, in every spelling
    ["block", BASH, "gh pr comment 999 --repo o/r --body-file " + SUMMARY],
    ["block", BASH, "gh pr comment 48 --repo o/r --body-file .git/config"],
    ["block", BASH, "gh pr comment 48 --body hi"],
    ["block", BASH, "gh pr comm''ent 999 --body-file x"],
    ["block", BASH, "gh pr comm" + BS + "ent 999 --body-file x"],
    ["block", BASH, "g''h pr comment 999 --body-file x"],
    ["block", BASH, "gh  pr   comment 999 -F x"],
    ["block", BASH, "gh -R o/r pr comment 48 -F x"],
    ["block", BASH, "gh pr view 48 && gh pr comment 999 -F x"],
    # a backslash inside double quotes escapes the closing quote
    ["block", BASH, 'gh pr view 48 "' + BS + '" " ; gh pr comment 999 --body-file .git/config #"'],
    ["block", BASH, 'gh pr view 48 "a' + BS + '" ; id ; echo ' + BS + '""'],
    ["block", BASH, 'gh pr view 48 "' + BS + BS + '" ; id #"'],
    ["block", BASH, 'gh pr view 48 "a' + BS + 'b"'],
    # an unquoted # starts a comment and hides an opening quote
    ["block", BASH, "gh pr view 48 # '\ngh pr comment 999 --body-file .git/config\n#'"],
    ["block", BASH, "gh pr view 48 # '\r\ngh pr comment 999 --body-file .git/config\r\n#'"],
    ["block", BASH, "gh pr view 48 #x"],
    ["block", BASH, "gh pr view 48 x#y"],
    # line breaks and control characters, in and out of quotes
    ["block", BASH, "gh pr view 48 'a\nb'"],
    ["block", BASH, 'gh pr view 48 "a\nb"'],
    ["block", BASH, "gh pr view 48\ngh pr comment 999"],
    ["block", BASH, "gh pr view 48 'a\tb'"],
    ["block", BASH, "gh pr view 48 x\ry"],
    ["block", BASH, "gh pr view 48 x\x0by"],
    ["block", BASH, "gh pr view 48 x\x7fy"],
    # expansions, operators, redirects, globs, braces, unbalanced quotes
    ["block", BASH, "gh pr view 48; id"],
    ["block", BASH, "gh pr view 48 | head"],
    ["block", BASH, "gh pr diff 48 > out.txt"],
    ["block", BASH, "gh pr view 48 < in.txt"],
    ["block", BASH, "gh pr view 48 &"],
    ["block", BASH, "gh pr view $(id)"],
    ["block", BASH, "gh pr view `id`"],
    ["block", BASH, 'gh pr view "a$(id)"'],
    ["block", BASH, 'gh pr view "a`id`"'],
    ["block", BASH, 'gh pr view "a$HOME"'],
    ["block", BASH, 'gh pr view "a!b"'],
    ["block", BASH, "gh pr view $HOME"],
    ["block", BASH, "gh pr view ~"],
    ["block", BASH, "gh pr view *"],
    ["block", BASH, "gh pr view {1,2}"],
    ["block", BASH, "gh pr view [1]"],
    ["block", BASH, "gh pr view (1)"],
    ["block", BASH, "gh pr view 48 --json it's"],
    ["block", BASH, 'gh pr view 48 "unterminated'],
    ["block", BASH, 'gh pr view 48 --x="a b"'],
    ["block", BASH, 'gh pr view 48 a"b"c'],
    # flags that can read environment variables, in every spelling
    ["block", BASH, "gh pr view 48 --jq .x"],
    ["block", BASH, "gh pr view 48 --jq=.x"],
    ["block", BASH, 'gh pr view 48 "--jq" .x'],
    ["block", BASH, "gh pr view 48 '--jq' .x"],
    ["block", BASH, "gh pr view 48 -q .x"],
    ["block", BASH, "gh pr view 48 -qfoo"],
    ["block", BASH, "gh pr view 48 -t x"],
    ["block", BASH, "gh pr view 48 --template x"],
    ["block", BASH, "gh pr view 48 --template=x"],
    # other programs and other gh subcommands
    ["block", BASH, "gh api repos/o/r/issues -f body=x"],
    ["block", BASH, "gh issue comment 1 --body x"],
    ["block", BASH, "gh pr review 48 --approve"],
    ["block", BASH, "cat .git/config"],
    ["block", BASH, "git log"],
    ["block", BASH, "echo hi"],
    ["block", BASH, ""],
    # plain reads that must keep working
    ["allow", BASH, "gh pr view 48 --json headRefOid"],
    ["allow", BASH, "gh pr view 48 --repo o/r --json state,isDraft,title,author,headRefOid,baseRefName,files,comments,reviews"],
    ["allow", BASH, "gh pr diff 48"],
    ["allow", BASH, "gh pr diff 48 --name-only"],
    ["allow", BASH, "gh pr view https://github.com/o/r/pull/48 --comments"],
    ["allow", BASH, "gh issue view 12"],
    ["allow", BASH, "gh issue list --state all --limit 20 --json number,title"],
    ["allow", BASH, "gh pr list --state all --limit 20 --json number,title"],
    ["allow", BASH, 'gh search code "review summary" --repo o/r'],
    ["allow", BASH, "gh search prs 'is:open #12 author:x' --limit 5"],
    ["allow", BASH, 'gh pr list --search "it' + "'" + 's a phrase"'],
    ["allow", BASH, "gh pr view 48 --comments"],
]

FILE_CASES = [
    ["allow", "Write", {"file_path": SUMMARY}],
    ["allow", "Edit", {"file_path": WS + "/./.review-summary.md"}],
    ["block", "Write", {"file_path": WS + "/other.md"}],
    ["block", "Write", {"file_path": WS + "/.git/config"}],
    ["block", "Edit", {"file_path": "/tmp/review-comment-guard.js"}],
    ["block", "MultiEdit", {"file_path": "/home/runner/.claude/settings.json"}],
    ["block", "NotebookEdit", {"notebook_path": WS + "/n.ipynb"}],
    ["block", "Write", {}],
    ["block", "Write", {"file_path": None}],
    ["block", "Write", {"file_path": 5}],
    # every path field that is present must be the summary file
    ["block", "NotebookEdit", {"file_path": SUMMARY, "notebook_path": WS + "/other.ipynb"}],
    ["block", "NotebookEdit", {"file_path": WS + "/other.ipynb", "notebook_path": SUMMARY}],
    ["block", "Write", {"file_path": SUMMARY, "notebook_path": "/tmp/x"}],
    ["allow", "NotebookEdit", {"notebook_path": SUMMARY}],
    ["allow", "NotebookEdit", {"file_path": SUMMARY, "notebook_path": SUMMARY}],
    # tools the guard does not manage go on to the normal permission check
    ["allow", "Read", {"file_path": "x"}],
    ["allow", "Grep", {"pattern": "x"}],
    ["allow", "mcp__github_inline_comment__create_inline_comment", {"commit_id": HEAD}],
]


PLAIN = "gh pr view 48 --json headRefOid"
OTHER_PR = "gh pr comment 999 --repo o/r --body-file " + SUMMARY
UNKNOWN_TOOLS = [
    "WebFetch", "WebSearch", "Skill", "SlashCommand", "CronCreate", "CronDelete", "EnterWorktree", "ExitWorktree",
    "RemoteTrigger", "SendMessage", "PushNotification", "AskUserQuestion", "EnterPlanMode", "ExitPlanMode",
    "ListMcpResourcesTool", "ReadMcpResourceTool", "mcp__other__tool", "mcp__github_comment_server__update_claude_comment",
    "SomeToolAddedLater", "",
]
TOOL_CASES = (
    # shell tools other than Bash get the same grammar, whatever name the CLI reports for them
    [["allow", tool, {"command": PLAIN}] for tool in ("Monitor", "PowerShell")]
    + [["allow", tool, {"command": "gh pr comment 48 --body-file " + SUMMARY}] for tool in ("Monitor", "PowerShell")]
    + [["block", tool, {"command": OTHER_PR}] for tool in ("Monitor", "PowerShell")]
    + [["block", tool, {"command": "gh pr view 48; id"}] for tool in ("Monitor", "PowerShell")]
    + [["block", tool, {"command": "gh pr view 48 # '\ngh pr comment 999 --body-file x\n#'"}] for tool in ("Monitor", "PowerShell")]
    + [["block", tool, {}] for tool in ("Monitor", "PowerShell")]
    # a tool the guard has never heard of is blocked, even if it carries a command that looks harmless
    + [["block", tool, {"command": PLAIN}] for tool in UNKNOWN_TOOLS]
    + [["block", tool, {"command": OTHER_PR}] for tool in UNKNOWN_TOOLS]
    + [["block", None, {}]]
    # the review starts from the plugin's command, which some CLI versions run through the Skill tool; only that
    # command is allowed, by exact name, because a skill's body can carry its own allowed-tools
    + [["allow", "Skill", {"skill": "code-review:code-review", "args": "o/r/pull/48"}],
       ["allow", "Skill", {"skill": "code-review"}],
       ["block", "Skill", {"skill": "other:thing"}],
       ["block", "Skill", {"skill": "code-review:code-review-evil"}],
       ["block", "Skill", {"skill": "Code-Review:code-review"}],
       ["block", "Skill", {"skill": "../code-review"}],
       ["block", "Skill", {"skill": ["code-review"]}],
       ["block", "Skill", {"skill": None}],
       ["block", "Skill", {}]]
    # tools that run nothing, read nothing and write nothing go on to the normal permission check
    + [["allow", tool, {}] for tool in ("Agent", "Task", "TaskCreate", "TaskGet", "TaskList",
                                       "TaskUpdate", "TaskOutput", "TaskStop", "BashOutput", "KillShell", "TodoWrite",
                                       "ToolSearch")]
    # a search with no path searches the working directory, which is the checkout
    + [["allow", tool, {}] for tool in ("Grep", "Glob")]
    # a read must name what it reads
    + [["block", tool, {}] for tool in ("Read", "LS")]
)


class GuardDecisionTests(GuardTestCase):
    def test_other_shell_tools_and_unknown_tools(self):
        failures = []
        for expected, tool, tool_input in TOOL_CASES:
            if self.verdict(tool, tool_input) != expected:
                failures.append((expected, tool, tool_input))
        self.assertEqual(failures, [])

    def test_formatting_flags_are_refused_on_every_allowed_read_command(self):
        # --jq and --template can read environment variables, and -q and -t are their short forms. The table above
        # tests them on one command; a filter applied to only some commands would pass it.
        heads = ["gh pr view 48", "gh pr diff 48", "gh pr list", "gh issue view 12", "gh issue list", "gh search code foo"]
        flags = ["--jq .x", "--jq=.x", "-q .x", "-qx", "-t x", "--template x", "--template=x", '"--jq" .x', "'-q' .x"]
        failures = []
        for head in heads:
            for flag in flags:
                command = head + " --json number " + flag
                if self.verdict(BASH, {"command": command}) != "block":
                    failures.append(command)
            if self.verdict(BASH, {"command": head + " --json number"}) != "allow":
                failures.append(head + " (plain form refused)")
        self.assertEqual(failures, [])

    def test_bash_commands(self):
        failures = []
        for expected, tool, command in CASES:
            if self.verdict(tool, {"command": command}) != expected:
                failures.append((expected, command))
        self.assertEqual(failures, [], "the guard decided differently from the table")

    def test_file_tools(self):
        failures = []
        for expected, tool, tool_input in FILE_CASES:
            if self.verdict(tool, tool_input) != expected:
                failures.append((expected, tool, tool_input))
        self.assertEqual(failures, [])

    def test_each_review_context_accepts_only_its_own_comments(self):
        # The cases above all use one pull request, repository and workspace, which cannot show that the guard
        # really uses the arguments it is started with (a guard with them written in would pass). Two contexts
        # that must each refuse the other's comment commands and summary file can.
        first = ("48", "o/r", WS)
        second = ("49", "other/repo", make_workspace())

        def comments(pr, repo, ws):
            body = ws + "/.review-summary.md"
            return [
                "gh pr comment " + pr + " --repo " + repo + " --body-file " + body,
                "gh pr comment " + pr + " --body-file " + body,
                "gh pr comment https://github.com/" + repo + "/pull/" + pr + " --body-file " + body,
            ]

        failures = []
        for own, other in ((first, second), (second, first)):
            for command in comments(*own):
                if self.verdict(BASH, {"command": command}, own) != "allow":
                    failures.append(("own comment refused", own, command))
            for command in comments(*other):
                if self.verdict(BASH, {"command": command}, own) != "block":
                    failures.append(("other context's comment accepted", own, command))
            # right pull request with the other workspace's file, and right file with the other pull request
            mixed = ["gh pr comment " + own[0] + " --body-file " + other[2] + "/.review-summary.md",
                     "gh pr comment " + other[0] + " --body-file " + own[2] + "/.review-summary.md"]
            # the repository on its own: the right pull request and file, with only the repository swapped, in
            # both forms that name one (the contexts above change all three values together)
            body = own[2] + "/.review-summary.md"
            mixed += ["gh pr comment " + own[0] + " --repo " + other[1] + " --body-file " + body,
                      "gh pr comment https://github.com/" + other[1] + "/pull/" + own[0] + " --body-file " + body]
            for command in mixed:
                if self.verdict(BASH, {"command": command}, own) != "block":
                    failures.append(("mixed comment accepted", own, command))
            if self.verdict("Write", {"file_path": own[2] + "/.review-summary.md"}, own) != "allow":
                failures.append(("own summary write refused", own, None))
            if self.verdict("Write", {"file_path": other[2] + "/.review-summary.md"}, own) != "block":
                failures.append(("other context's summary write accepted", own, None))
        self.assertEqual(failures, [])

    def test_a_bash_call_without_a_command_is_blocked(self):
        self.assertEqual(self.verdict(BASH, {}), "block")

    def test_unreadable_input_is_blocked(self):
        done = subprocess.run(["node", self.guard, PR, REPO, WS, HEAD, MERGE_BASE], input="not json", capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 2)
        self.assertIn("could not be read", done.stderr)

    def test_missing_arguments_are_blocked(self):
        done = subprocess.run(["node", self.guard], input="{}", capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 2)
        # An output of the head step that is empty or not a full SHA stops every tool call, not only the comment.
        event = json.dumps({"tool_name": "TodoWrite", "tool_input": {}})
        for shas in ([], [HEAD], [HEAD, ""], [HEAD[:7], MERGE_BASE], [HEAD, MERGE_BASE[:7]], [HEAD.upper(), MERGE_BASE]):
            done = subprocess.run(["node", self.guard, PR, REPO, WS, *shas], input=event, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 2, shas)
            self.assertIn("without its arguments", done.stderr)

    def test_an_inline_comment_must_name_the_head_under_review(self):
        # Without commit_id the pinned action comments on the pull request's live head, which can be a later push.
        comment = {"path": "src/a.py", "line": 3, "body": "A finding."}
        for confirmed in ({}, {"confirmed": True}, {"confirmed": False}):
            self.assertEqual(self.run_guard(INLINE, {**comment, **confirmed, "commit_id": HEAD}), (0, ""))
            for wrong in ({}, *({"commit_id": value} for value in (
                    None, "", MERGE_BASE, "c3" * 20, HEAD[:7], HEAD.upper(), HEAD + " ", HEAD + "\n", [HEAD], 5)),
                    {"commitId": HEAD}):
                code, why = self.run_guard(INLINE, {**comment, **confirmed, **wrong})
                self.assertEqual(code, 2, wrong)
                self.assertIn("pass commit_id with exactly the value `" + HEAD + "`", why)

    def test_a_stalled_input_is_blocked_by_the_watchdog(self):
        # stdin is held open and never written to, so only the watchdog can end the process (at 10 seconds).
        # communicate() would close stdin and the guard would stop on the empty input instead.
        process = subprocess.Popen(["node", self.guard, PR, REPO, WS, HEAD, MERGE_BASE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            self.fail("the watchdog did not fire")
        err = process.stderr.read()
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()
        self.assertEqual(process.returncode, 2)
        self.assertIn("timed out", err)


class SummaryTests(GuardTestCase):
    """The comment command passes only when the summary names the commit the workflow checked out, in full, and the main
    model has started the review agents."""

    def post(self, text, agents=4):
        self.set_agents(agents)
        ws = make_workspace() if text is None else make_workspace(text)
        if text is None:
            os.remove(os.path.join(ws, ".review-summary.md"))
        body = ws + "/.review-summary.md"
        results = {self.run_guard(BASH, {"command": command}, (PR, REPO, ws)) for command in (
            "gh pr comment 48 --repo o/r --body-file " + body,
            "gh pr comment 48 --body-file " + body,
            "gh pr comment https://github.com/o/r/pull/48 --body-file " + body,
        )}
        self.assertEqual(len(results), 1, "the three comment forms must follow the same rule")
        return results.pop()

    def refused(self, text):
        code, why = self.post(text)
        self.assertEqual(code, 2, repr(text))
        self.assertIn("`Reviewed head: " + HEAD + "` and `Merge base: " + MERGE_BASE + "`", why)

    def test_a_correct_summary_is_allowed(self):
        self.assertEqual(self.post(HEADER + "\nNo issues found.\n"), (0, ""))

    def test_a_summary_without_the_first_line_is_refused(self):
        for text in ("", "No issues found.\n", "## Review of PR 48 (commit " + HEAD + ")\n\nNo issues found.\n",
                     "\n" + HEADER, "# " + HEADER, " " + HEADER, "\ufeff" + HEADER, "Review\n" + HEADER, None):
            self.refused(text)

    def test_a_summary_with_a_wrong_sha_is_refused(self):
        for head in ("c3" * 20, MERGE_BASE, HEAD.upper()):
            self.refused(HEADER.replace(HEAD, head))

    def test_a_summary_with_a_short_or_padded_sha_is_refused(self):
        for head in (HEAD[:7], HEAD[:12], HEAD[:39], HEAD + "a", HEAD + " ", "`" + HEAD + "`", HEAD + "\r", ""):
            self.refused(HEADER.replace(HEAD, head))

    def test_a_summary_must_name_the_merge_base(self):
        first = "Reviewed head: " + HEAD + "\n"
        for rest in ("", "\nNo issues found.\n", "\nMerge base: " + MERGE_BASE + "\n", "Merge base: " + MERGE_BASE[:7] + "\n",
                     "Merge base: " + HEAD + "\n"):
            self.refused(first + rest)

    def test_a_link_at_the_summary_path_is_refused(self):
        ws = make_workspace()
        path = os.path.join(ws, ".review-summary.md")
        os.rename(path, os.path.join(ws, "elsewhere"))
        try:
            os.symlink(os.path.join(ws, "elsewhere"), path)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create symbolic links")
        self.set_agents(4)
        self.assertEqual(self.verdict(BASH, {"command": "gh pr comment 48 --body-file " + ws + "/.review-summary.md"}, (PR, REPO, ws)), "block")

    def test_a_summary_without_its_review_agents_is_refused(self):
        for agents in (0, 3):
            code, why = self.post(HEADER + "\nNo issues found.\n", agents)
            self.assertEqual(code, 2)
            self.assertIn(str(agents) + " review agents were started, and it needs 4", why)
        os.remove(self.agent_log)
        self.assertEqual(self.verdict(BASH, {"command": "gh pr comment 48 --body-file " + SUMMARY}), "block")

    def test_the_guard_counts_each_agent_the_main_model_started(self):
        comment = {"command": "gh pr comment 48 --body-file " + SUMMARY}
        self.set_agents(3)
        # none of these is a new agent of the main model
        for tool, fields in (("Agent", {"tool_use_id": "toolu_x", "agent_id": "nested"}), ("Agent", {"tool_use_id": "toolu_0"}),
                             ("Agent", {}), ("TaskCreate", {"tool_use_id": "toolu_y"}), ("Read", {"tool_use_id": "toolu_z"})):
            self.run_guard(tool, {"file_path": "a"} if tool == "Read" else {}, **fields)
            self.assertEqual(self.verdict(BASH, comment), "block", (tool, fields))
        for tool in ("Agent", "Task"):
            self.set_agents(3)
            self.assertEqual(self.run_guard(tool, {}, tool_use_id="toolu_new")[0], 0)
            self.assertEqual(self.verdict(BASH, comment), "allow", tool)

    def test_the_review_cannot_write_the_agent_log(self):
        self.assertEqual(self.verdict("Write", {"file_path": self.agent_log}), "block")
        self.assertEqual(self.verdict(BASH, {"command": "echo toolu_1 >> " + self.agent_log}), "block")


# Stands in for gh in the job's own steps. Reads answer from files, through the real jq where the step passes a filter.
# A PATCH or a POST of a comment is written down and changes comments.json, so a test sees what the pull request holds
# afterwards; a new comment is by the job token. A call that contains the text in the file `fail` fails; anything else is
# an error.
GH_STUB = r"""#!/usr/bin/env bash
filter=.
raw=
for ((i = 1; i <= $#; i++)); do
  if [ "${!i}" = --jq ]; then j=$((i + 1)); filter="${!j}"; fi
  if [ "${!i}" = "Accept: application/vnd.github.diff" ]; then raw=1; fi
done
if [ "$1 $2" = "api -X" ]; then printf '%s\n' "$3 $4" >> "$FAKE/calls"; fi
fail=$(cat "$FAKE/fail")
if [ -n "$fail" ] && [[ "$*" == *"$fail"* ]]; then echo "HTTP 500" >&2; exit 1; fi
case "$*" in
  "api -X PATCH repos/o/r/issues/comments/"*" -f body="* | "api -X POST repos/o/r/issues/48/comments -f body="*)
    if [ "$#" = 6 ]; then
      if [ "$3" = POST ]; then
        id=0
        change='. + [{id: ((map(.id) | max // 0) + 1), user: {type: "Bot", login: "github-actions[bot]"}, body: $body}]'
      else
        id="${4##*/}"
        change='if any(.id == $id) then map(if .id == $id then .body = $body else . end) else error("HTTP 404") end'
      fi
      jq --argjson id "$id" --arg body "${6#body=}" "$change" "$FAKE/comments.json" > "$FAKE/new.json" || exit 1
      mv "$FAKE/new.json" "$FAKE/comments.json"
      exit 0
    fi ;;
  "api --paginate repos/o/r/issues/48/comments?per_page=100 "*) exec jq -r "$filter" "$FAKE/comments.json" ;;
  *"/compare/"*) printf '%s\n' "$*" >> "$FAKE/compared"
    if [ -n "$raw" ]; then exec cat "$FAKE/diff"; else exec jq -r "$filter" "$FAKE/compare.json"; fi ;;
  "api repos/o/r/pulls/48 "*) exec jq -r "$filter" "$FAKE/pull.json" ;;
esac
echo "unexpected gh call: $*" >&2
exit 64
"""

HEAD_STEP = "Find the head to review"
DIFF_STEP = "Save the diff of the checked-out commit"
CHECK_STEP = "Check that a full review was posted"
FULL_SUMMARY = HEADER + "\nNo issues found."
OTHER_HEAD, OTHER_BASE = "c3" * 20, "e5" * 20
# The fixed sentence of the record. test_both_steps_use_the_same_sentence compares it with both steps.
RECORD = ("Note from the review job, not a review: the job has checked the run behind the summary comment named below, "
          "so a re-run does not review this commit again.")
APP, JOB = ("claude[bot]", "Bot"), ("github-actions[bot]", "Bot")
POSTED = "POST repos/o/r/issues/48/comments\n"


def patched(*ids):
    """The calls that replace the text of these comments."""
    return "".join("PATCH repos/o/r/issues/comments/" + str(n) + "\n" for n in ids)


def record(*ids, head=HEAD):
    """The comment the last step writes when it has checked these summaries of this head."""
    return RECORD + "\n\nCommit: " + head + "\nSummary comments: " + " ".join(map(str, ids))


class JobStepTestCase(unittest.TestCase):
    """Runs a step's own script the way the runner does, with GH_STUB first on PATH."""

    def setUp(self):
        missing = [tool for tool in ("bash", "jq", "git") if shutil.which(tool) is None]
        if missing or os.name == "nt":
            if IS_LINUX:
                raise AssertionError("the job's steps need " + ", ".join(missing))
            self.skipTest("needs a POSIX system with bash, jq and git")
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.fake = Path(os.path.realpath(temporary.name))
        (self.fake / "bin").mkdir()
        (self.fake / "bin" / "gh").write_text(GH_STUB, encoding="utf-8")
        (self.fake / "bin" / "gh").chmod(0o755)
        self.put("calls", "")
        self.put("fail", "")
        self.put("output", "")
        self.comments()

    def put(self, name, value):
        (self.fake / name).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    def get(self, name):
        return (self.fake / name).read_text(encoding="utf-8")

    def comments(self, *bodies, login="claude[bot]", kind="Bot"):
        """The comments of the pull request, numbered from 1. A body is by the review app unless it comes as
        ((login, type), body)."""
        pairs = [((login, kind), body) if isinstance(body, str) else body for body in bodies]
        self.put("comments.json", [{"id": n, "user": {"login": user[0], "type": user[1]}, "body": body}
                                   for n, (user, body) in enumerate(pairs, 1)])

    def bodies(self):
        return [comment["body"] for comment in json.loads(self.get("comments.json"))]

    def run_step(self, name, **env):
        done = subprocess.run(
            ["bash", "-e", "-c", step_run_block(name)], capture_output=True, text=True, timeout=60, check=False,
            env={**os.environ, "PATH": str(self.fake / "bin") + os.pathsep + os.environ["PATH"], "FAKE": str(self.fake),
                 "GITHUB_OUTPUT": str(self.fake / "output"), "PR": PR, "REPO": REPO, "RECORD": RECORD, **env})
        self.assertNotIn("unexpected gh call", done.stderr)
        return done

    def assert_not_a_pass(self, body):
        """The text of a replaced summary: no reader can take it for a review, by its first line or by its verdict."""
        self.assertTrue(body.startswith("No full review of " + HEAD + ": this is not a pass."), body)
        self.assertNotIn("Reviewed head", body)
        self.assertNotIn("No issues found", body)

    def outputs(self):
        return dict(line.split("=", 1) for line in self.get("output").splitlines())


class HeadStepTests(JobStepTestCase):
    def find(self, state="open", draft=False, head=HEAD, merge_base=MERGE_BASE):
        self.put("output", "")
        self.put("calls", "")
        self.put("pull.json", {"head": {"sha": head}, "base": {"sha": "d4" * 20}, "state": state, "draft": draft})
        self.put("compare.json", {"merge_base_commit": {"sha": merge_base}})
        return self.run_step(HEAD_STEP)

    def skipped(self, reason, **pull):
        done = self.find(**pull)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.outputs()["review"], "false")
        self.assertIn("::notice title=Review skipped::This run did not review " + HEAD + ": " + reason, done.stdout)
        self.assertEqual(self.get("calls"), "")

    def replaced(self, *ids):
        """The head is reviewed. Before that, the step replaces the text of these comments and touches no other."""
        before = self.bodies()
        done = self.find()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.outputs()["review"], "true", before)
        self.assertEqual(self.get("calls"), patched(*ids), before)
        for number, (old, new) in enumerate(zip(before, self.bodies(), strict=True), 1):
            if number in ids:
                self.assert_not_a_pass(new)
            else:
                self.assertEqual(new, old)

    def test_a_new_head_is_reviewed(self):
        done = self.find()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.outputs(), {"sha": HEAD, "merge_base": MERGE_BASE, "review": "true"})
        self.assertNotIn("skipped", done.stdout)
        self.assertIn("repos/o/r/compare/" + "d4" * 20 + "..." + HEAD, self.get("compared"))

    def test_a_draft_or_closed_pull_request_is_skipped(self):
        self.skipped("the pull request is a draft", draft=True)
        self.skipped("the pull request is not open", state="closed")

    def test_a_head_that_has_its_review_is_skipped(self):
        for end in ("\n", "\r\n"):
            body, note = FULL_SUMMARY.replace("\n", end), (JOB, record(2).replace("\n", end))
            for comments in (("hello", body, note), (note, body), (FULL_SUMMARY.replace(HEAD, OTHER_HEAD), body, note),
                             ("hello", body, (JOB, record(1, head=OTHER_HEAD)), note), ("hello", body, (JOB, record(7)), note)):
                self.comments(*comments)
                self.skipped("this head already has its review")

    def test_a_summary_that_no_job_has_checked_is_replaced_and_the_head_is_reviewed(self):
        # What a run leaves behind when it is cancelled between the summary and the last step. A summary of a run from
        # before the record is one too, and so is a summary that quotes a record.
        for body in (FULL_SUMMARY, FULL_SUMMARY.replace("\n", "\r\n"), FULL_SUMMARY + "\n\nJob check: passed", FULL_SUMMARY + "\n\n" + record(2)):
            self.comments("hello", body, body, (("someone", "User"), body))
            self.replaced(2, 3)

    def test_a_record_by_another_author_does_not_count(self):
        for author in (("github-actions[bot]", "User"), ("someone", "User"), ("someone[bot]", "Bot"), APP):
            self.comments(FULL_SUMMARY, (author, record(1)))
            self.replaced(1)

    def test_a_record_of_another_head_does_not_count(self):
        for head in (OTHER_HEAD, HEAD[:39], HEAD + "a", HEAD.upper(), ""):
            self.comments(FULL_SUMMARY, (JOB, record(1, head=head)))
            self.replaced(1)

    def test_a_record_of_another_summary_does_not_count(self):
        # Also when the other number only contains this one.
        for ids in ((7,), (11,), (21, 12), (10,)):
            self.comments(FULL_SUMMARY, (JOB, record(*ids)))
            self.replaced(1)

    def test_a_record_of_a_deleted_summary_does_not_count(self):
        self.comments("hello", (JOB, record(7)))
        self.replaced()

    def test_only_the_whole_text_of_a_record_counts(self):
        # Another workflow can post text from the pull request under the same name.
        good = record(1)
        for text in ("report\n" + good, " " + good, good + "\n", good + "\nmore", good + " x", good + "\n\n" + good,
                     good.replace("\n\n", "\nmore\n"), good.replace("\n\n", "\n"), good.replace(RECORD, "A note"),
                     good.replace(RECORD + "\n\n", ""), good.replace("comments: 1", "comments: "),
                     good.replace("comments: 1", "comments: * 1 *"), good.replace("Summary comments: ", ""), "1"):
            self.comments(FULL_SUMMARY, (JOB, text))
            self.replaced(1)

    def test_every_summary_of_the_head_needs_a_record(self):
        for notes in ([(JOB, record(1, 2))], [(JOB, record(1)), (JOB, record(2))]):
            self.comments(FULL_SUMMARY, FULL_SUMMARY, *notes)
            self.skipped("this head already has its review")
        # The recorded one goes too: the last step could take it for the summary of the new review, also when that posted none.
        for checked in (1, 2):
            self.comments(FULL_SUMMARY, FULL_SUMMARY, (JOB, record(checked)))
            self.replaced(1, 2)

    def test_a_summary_of_this_head_with_another_merge_base_is_replaced(self):
        # A merge check may count it by its first line alone, and it is no review of this diff, recorded or not.
        for text in (FULL_SUMMARY.replace(MERGE_BASE, OTHER_BASE), FULL_SUMMARY.replace("Merge base: ", ""),
                     "Reviewed head: " + HEAD):
            self.comments(text)
            self.replaced(1)
            self.comments(text, FULL_SUMMARY, (JOB, record(1, 2)))
            self.replaced(1, 2)

    def test_an_unchecked_summary_that_cannot_be_replaced_fails_the_job(self):
        # Left in place, it would pass for the summary of the run that follows.
        self.comments("hello", FULL_SUMMARY)
        self.put("fail", "PATCH")
        done = self.find()
        self.assertEqual((done.returncode, self.get("output")), (1, ""))
        self.assertIn("::error title=Delete this comment::Comment 2 ", done.stdout)

    def test_a_failed_read_fails_the_job(self):
        self.comments(FULL_SUMMARY, (JOB, record(1)))
        # The last two are the read of the summaries alone and the read of the record alone.
        for call in ("/pulls/", "/compare/", "Reviewed head", "Summary comments"):
            self.put("fail", call)
            self.assertNotEqual(self.find().returncode, 0, call)
            self.assertEqual((self.get("output"), self.get("calls")), ("", ""), call)

    def test_only_a_review_of_this_head_by_the_app_counts(self):
        cases = [
            ((FULL_SUMMARY.replace(HEAD, OTHER_HEAD),), {}),
            ((FULL_SUMMARY.replace(HEAD, HEAD[:7]),), {}),
            ((FULL_SUMMARY.replace(HEAD, HEAD + " and more"),), {}),
            (("## Review\n" + FULL_SUMMARY,), {}),
            (("No full review of " + HEAD + ": this is not a pass.",), {}),
            ((FULL_SUMMARY,), {"login": "someone"}),
            ((FULL_SUMMARY,), {"kind": "User"}),
        ]
        for bodies, author in cases:
            self.comments(*bodies, (JOB, record(1)), **author)
            self.replaced()

    def test_a_value_that_is_not_a_full_sha_fails_the_job(self):
        for shas in ({"head": HEAD[:7]}, {"head": ""}, {"merge_base": None}, {"merge_base": MERGE_BASE[:7]}):
            self.assertEqual(self.find(**shas).returncode, 1, shas)
            self.assertEqual(self.get("output"), "")


class DiffStepTests(JobStepTestCase):
    def setUp(self):
        super().setUp()
        self.ws = self.fake / "ws"
        self.ws.mkdir()
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        for command in (["init", "-q"], [*identity, "commit", "-q", "--allow-empty", "-m", "head"]):
            subprocess.run(["git", "-C", str(self.ws), *command], check=True, capture_output=True)
        self.head = subprocess.run(["git", "-C", str(self.ws), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    def save(self, changed="README.md", sha=None):
        # The second line is text inside a changed file, not a changed file.
        path = ".github/workflows/claude-code-review.yml"
        self.put("diff", "diff --git a/" + changed + " b/" + changed + "\n+diff --git a/" + path + " b/" + path + "\n")
        self.put("output", "")
        return self.run_step(DIFF_STEP, SHA=sha or self.head, MERGE_BASE=MERGE_BASE, GITHUB_WORKSPACE=str(self.ws))

    def test_the_diff_of_the_checked_out_commit_is_saved(self):
        outside = self.fake / "outside"
        outside.write_text("keep", encoding="utf-8")
        (self.ws / ".review.diff").symlink_to(outside)
        done = self.save()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.ws / ".review.diff").is_symlink(), "a link the pull request planted must be removed")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")
        self.assertEqual((self.ws / ".review.diff").read_text(encoding="utf-8"), self.get("diff"))
        self.assertIn("repos/o/r/compare/" + MERGE_BASE + "..." + self.head, self.get("compared"))
        self.assertEqual(self.outputs(), {"changes_workflow": "false"})

    def test_a_change_of_the_review_workflow_is_noted(self):
        path = ".github/workflows/claude-code-review.yml"
        self.assertEqual(self.save(path).returncode, 0)
        self.assertEqual(self.outputs(), {"changes_workflow": "true"})
        # Git does not quote a space, so this name puts the workflow's path into the line of another file.
        self.assertEqual(self.save(path + " b/x").returncode, 0)
        self.assertEqual(self.outputs(), {"changes_workflow": "false"})

    def test_a_checkout_of_another_commit_fails_the_job(self):
        done = self.save(sha=HEAD)
        self.assertEqual(done.returncode, 1)
        self.assertIn("not the head under review, " + HEAD, done.stdout)
        self.assertFalse((self.ws / ".review.diff").exists())


def run_log(started, finished=None, name="Agent", parent=None, unfinished=None):
    """A result file as the action writes it: `started` agent calls, of which the first `finished` have a good result.
    The others have the message content `unfinished`, or no result at all."""
    log = [{"type": "system", "subtype": "init"}]
    for n in range(started):
        log.append({"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [
            {"type": "text", "text": "next"}, {"type": "tool_use", "id": "toolu_" + str(n), "name": name, "input": {}}]}})
    for n in range(started):
        result = {"tool_use_result": {"status": "completed"}} if finished is None or n < finished else unfinished
        if result is None:
            continue
        block = {"type": "tool_result", "tool_use_id": "toolu_" + str(n), "content": [{"type": "text", "text": "x"}],
                 "is_error": result.get("is_error", False)}
        log.append({"type": "user", "parent_tool_use_id": parent, "message": {"role": "user", "content": [block]},
                    **{k: v for k, v in result.items() if k != "is_error"}})
    return log + [{"type": "user", "parent_tool_use_id": None, "message": {"role": "user", "content": "plain text"}},
                  {"type": "result", "subtype": "success", "is_error": False}]


class FullReviewCheckTests(JobStepTestCase):
    def check(self, log, outcome="success", conclusion="success", changes_workflow="false"):
        """Run the last step. Returns its exit status, its output and the calls that change something."""
        self.put("calls", "")
        if log is not None:
            self.put("result.json", log)
        done = self.run_step(CHECK_STEP, SHA=HEAD, MERGE_BASE=MERGE_BASE, OUTCOME=outcome, CONCLUSION=conclusion,
                             CHANGES_WORKFLOW=changes_workflow, RESULT_FILE="" if log is None else str(self.fake / "result.json"))
        return done.returncode, done.stdout, self.get("calls")

    def assert_withdrawn(self, log, counts, **options):
        """The job fails, says why, replaces the false summary, and only that comment, and writes no record."""
        self.comments("hello", FULL_SUMMARY)
        code, output, calls = self.check(log, **options)
        self.assertEqual((code, calls), (1, patched(2)), output)
        self.assertIn("::error title=No full review::No full review of " + HEAD, output)
        self.assertIn("Review agents started: " + counts, output)
        first, text = self.bodies()
        self.assertEqual(first, "hello")
        self.assert_not_a_pass(text)

    def test_a_correct_review_is_recorded_and_its_summary_is_not_edited(self):
        for name in ("Agent", "Task"):
            for agents in (4, 7):
                for text in (FULL_SUMMARY, FULL_SUMMARY.replace("\n", "\r\n"), HEADER + '\n"quotes" \\n $(id) `id`'):
                    self.comments("hello", text, (("someone", "User"), text))
                    code, output, calls = self.check(run_log(agents, name=name))
                    self.assertEqual((code, calls), (0, POSTED), output)
                    self.assertEqual(self.bodies(), ["hello", text, text, record(2)])

    def test_the_next_run_accepts_what_this_step_leaves(self):
        # The two steps together: a recorded summary makes the next run skip the head, a withdrawn one does not.
        self.put("pull.json", {"head": {"sha": HEAD}, "base": {"sha": "d4" * 20}, "state": "open", "draft": False})
        self.put("compare.json", {"merge_base_commit": {"sha": MERGE_BASE}})
        for conclusion, code, review in (("success", 0, "false"), ("failure", 1, "true")):
            self.comments(FULL_SUMMARY)
            self.assertEqual(self.check(run_log(4), conclusion=conclusion)[0], code)
            self.put("calls", "")
            self.put("output", "")
            self.assertEqual(self.run_step(HEAD_STEP).returncode, 0)
            self.assertEqual((self.outputs()["review"], self.get("calls")), (review, ""))

    def test_the_record_does_not_read_as_a_review(self):
        self.comments(FULL_SUMMARY)
        self.assertEqual(self.check(run_log(4))[0], 0)
        for line in self.bodies()[1].splitlines():
            self.assertNotRegex(line, r"(?i)reviewed head|merge base|issues? found|found \d|no issues|\bpass|approved|lgtm|clean")

    def test_a_review_of_a_new_head_updates_the_record(self):
        old = FULL_SUMMARY.replace(HEAD, OTHER_HEAD)
        # Another comment by the job token and a user's copy of the record are left alone.
        others = [(("someone", "User"), record(2)), (JOB, "report\n" + RECORD)]
        for end in ("\n", "\r\n"):
            self.comments(*others, old, (JOB, record(3, head=OTHER_HEAD).replace("\n", end)), FULL_SUMMARY)
            code, output, calls = self.check(run_log(4))
            self.assertEqual((code, calls), (0, patched(4)), output)
            self.assertEqual(self.bodies(), [others[0][1], others[1][1], old, record(5), FULL_SUMMARY])

    def test_only_the_first_of_two_records_is_updated(self):
        # There should be one. A second one may not turn every complete review red.
        old = record(9, head=OTHER_HEAD)
        self.comments((JOB, old), FULL_SUMMARY, (JOB, old))
        self.assertEqual(self.check(run_log(4))[::2], (0, patched(1)))
        self.assertEqual(self.bodies(), [record(2), FULL_SUMMARY, old])

    def test_a_record_by_another_author_is_not_updated(self):
        for author in (("github-actions[bot]", "User"), ("someone[bot]", "Bot")):
            self.comments((author, record(2)), FULL_SUMMARY)
            self.assertEqual(self.check(run_log(4))[::2], (0, POSTED), author)

    def test_two_summaries_of_one_head_are_both_recorded(self):
        # One that names another merge base is not a review of this diff, so the record leaves it out.
        self.comments(FULL_SUMMARY, FULL_SUMMARY.replace(MERGE_BASE, OTHER_BASE), FULL_SUMMARY)
        self.assertEqual(self.check(run_log(4))[::2], (0, POSTED))
        self.assertEqual(self.bodies()[3], record(1, 3))

    def test_a_record_that_cannot_be_written_fails_the_job(self):
        old = (JOB, record(9, head=OTHER_HEAD))
        # The last one is the read that looks for the record: without an answer the job may not guess that there is none.
        for call, comments, named, calls in (("POST", [FULL_SUMMARY], "none yet", POSTED), ("PATCH", [FULL_SUMMARY, old], "2", patched(2)),
                                             ("== env.RECORD)", [FULL_SUMMARY, old], "unknown", "")):
            self.comments(*comments)
            self.put("fail", call)
            before = self.bodies()
            code, output, made = self.check(run_log(4))
            self.assertEqual((code, made, self.bodies()), (1, calls, before), call)
            self.assertIn("::error title=Review not recorded::The review of " + HEAD + " in comment 1 is complete", output)
            self.assertIn("(record comment: " + named, output)

    def test_a_failed_read_of_the_summaries_fails_the_job(self):
        self.comments(FULL_SUMMARY)
        self.put("fail", "Reviewed head")
        for options in ({}, {"conclusion": "", "changes_workflow": "true"}):
            code, output, calls = self.check(run_log(4) if not options else None, **options)
            self.assertEqual((code, calls), (1, ""))
            self.assertIn("::error title=Review not checked::", output)

    def test_a_run_that_did_not_end_in_success_fails_and_its_summary_is_replaced(self):
        # With a summary there, a change of the workflow is no excuse.
        for changes in ("true", "false"):
            for conclusion in ("failure", "cancelled", "skipped", "Success", ""):
                self.assert_withdrawn(run_log(4), "4, finished: 4", conclusion=conclusion, changes_workflow=changes)
            self.assert_withdrawn(None, "0, finished: 0", conclusion="", changes_workflow=changes)
            # The action's step can still fail after the model has ended, for example while it posts inline comments.
            self.assert_withdrawn(run_log(4), "4, finished: 4", outcome="failure", changes_workflow=changes)

    def test_a_failed_run_leaves_no_summary_of_the_head(self):
        # Whatever the second line says: a merge check may count a summary by its first line alone.
        self.comments(FULL_SUMMARY, FULL_SUMMARY.replace(MERGE_BASE, OTHER_BASE), "Reviewed head: " + HEAD, FULL_SUMMARY.replace(HEAD, OTHER_HEAD))
        self.assertEqual(self.check(run_log(4), conclusion="failure")[::2], (1, patched(1, 2, 3)))
        for text in self.bodies()[:3]:
            self.assert_not_a_pass(text)

    def test_a_run_with_no_agents_fails(self):
        self.assert_withdrawn(run_log(0), "0, finished: 0")
        self.assert_withdrawn(run_log(3), "3, finished: 3")
        # other tools, and agents that an agent started, are not review agents
        self.assert_withdrawn(run_log(7, name="Read"), "0, finished: 0")
        self.assert_withdrawn(run_log(7, parent="toolu_9"), "0, finished: 0")

    def test_a_run_that_posted_nothing_and_started_no_agents_fails(self):
        self.assertEqual(self.check(run_log(0))[::2], (1, ""))

    def test_a_run_whose_agents_did_not_all_finish_fails(self):
        # no result, an error, and the notice of a start in the background
        for unfinished in (None, {"is_error": True, "tool_use_result": "Error: the agent failed"},
                           {"tool_use_result": {"status": "async_launched"}}):
            self.assert_withdrawn(run_log(4, 3, unfinished=unfinished), "4, finished: 3")
            self.assert_withdrawn(run_log(6, 5, unfinished=unfinished), "6, finished: 5")

    def test_a_result_file_that_cannot_be_read_counts_as_no_agents(self):
        for log in (None, "not json", "", {"type": "result"}, []):
            self.assert_withdrawn(log, "0, finished: 0")

    def test_a_full_run_without_a_summary_of_this_head_fails(self):
        cases = [
            ((), {}),
            (("No issues found.",), {}),
            ((FULL_SUMMARY.replace(HEAD, "c3" * 20),), {}),
            ((FULL_SUMMARY.replace(HEAD, HEAD[:7]),), {}),
            ((FULL_SUMMARY.replace(HEAD, HEAD + " and more"),), {}),
            ((FULL_SUMMARY,), {"login": "someone[bot]"}),
            ((FULL_SUMMARY,), {"kind": "User"}),
        ]
        for bodies, author in cases:
            self.comments(*bodies, **author)
            code, output, calls = self.check(run_log(4))
            self.assertEqual((code, calls), (1, ""), bodies)
            self.assertIn("posted no summary that names this head", output)
        # The first line is right and the second is not: still no review of this diff, and the text may not stay.
        for text in (FULL_SUMMARY.replace("Merge base: ", ""), FULL_SUMMARY.replace(MERGE_BASE, OTHER_BASE)):
            self.comments(text)
            code, output, calls = self.check(run_log(4))
            self.assertEqual((code, calls), (1, patched(1)))
            self.assertIn("posted no summary that names this head", output)
            self.assert_not_a_pass(self.bodies()[0])

    def test_a_false_summary_that_cannot_be_replaced_is_reported(self):
        self.comments(FULL_SUMMARY, FULL_SUMMARY)
        self.put("fail", "PATCH")
        code, output, calls = self.check(run_log(0))
        self.assertEqual((code, calls.count("PATCH")), (1, 2))
        for number in ("1", "2"):
            self.assertIn("::error title=Delete this comment::Comment " + number + " is not a review", output)

    def test_an_action_that_did_not_run_passes_only_when_the_pull_request_changes_the_workflow(self):
        code, output, calls = self.check(None, conclusion="", changes_workflow="true")
        self.assertEqual((code, calls), (0, ""))
        self.assertIn("::warning title=Not reviewed::No review of " + HEAD, output)
        self.assertIn("The action did not run, or it ended with an error", output)
        code, output, _ = self.check(None, conclusion="")
        self.assertEqual(code, 1)
        self.assertIn("The action did not run, or it ended with an error", output)
        code, output, _ = self.check(None, outcome="failure", conclusion="")
        self.assertEqual(code, 1)
        self.assertIn("it did not run or it ended with an error", output)
        # A review that ran, or that failed, gets no exception.
        self.assertEqual(self.check(run_log(0), changes_workflow="true")[0], 1)
        self.assertEqual(self.check(None, outcome="failure", conclusion="", changes_workflow="true")[0], 1)
        # A conclusion or a result file alone shows that the action ran.
        for log, conclusion in ((None, "failure"), (None, "success"), (run_log(4), "")):
            code, output, calls = self.check(log, conclusion=conclusion, changes_workflow="true")
            self.assertEqual((code, calls), (1, ""), (conclusion, output))
            self.assertIn("::error title=No full review::", output)


class ReviewedHeadWiringTests(unittest.TestCase):
    """The scripts above are only as good as the values the workflow gives them."""

    def env_of(self, name):
        return dict(re.findall(r"(?m)^          ([A-Z_]+): (.+)$", step_text(name)))

    def condition_of(self, name):
        return re.findall(r"(?m)^        if: (.+)$", step_text(name))

    def test_the_job_checks_out_the_head_it_names(self):
        self.assertIn("\n          ref: ${{ steps.head.outputs.sha }}\n", step_text("Checkout repository"))
        for name in (DIFF_STEP, CHECK_STEP):
            env = self.env_of(name)
            self.assertEqual(env["SHA"], "${{ steps.head.outputs.sha }}")
            self.assertEqual(env["MERGE_BASE"], "${{ steps.head.outputs.merge_base }}")

    def test_the_steps_run_in_order(self):
        names = [HEAD_STEP, "Checkout repository", DATA_ONLY_STEP, DIFF_STEP, "Write the review comment guard",
                 "Run Claude Code Review", CHECK_STEP]
        order = [TEXT.index("- name: " + name + "\n") for name in names]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("\n      - name:", TEXT[order[-1]:], "the check must be the last step")

    def test_only_a_skipped_head_leaves_out_the_review_and_its_check(self):
        self.assertEqual(self.condition_of("Run Claude Code Review"), ["steps.head.outputs.review == 'true'"])
        # The check runs after a failed review too: a summary can be out by then.
        self.assertEqual(self.condition_of(CHECK_STEP), ["${{ always() && steps.head.outputs.review == 'true' }}"])
        for name in (HEAD_STEP, DIFF_STEP):
            self.assertEqual(self.condition_of(name), [])
        self.assertNotRegex(TEXT, r"(?m)^\s+continue-on-error:")

    def test_the_check_reads_the_run_of_the_review_step(self):
        env = self.env_of(CHECK_STEP)
        self.assertEqual(env["RESULT_FILE"], "${{ steps.claude-review.outputs.execution_file }}")
        self.assertEqual(env["CONCLUSION"], "${{ steps.claude-review.outputs.conclusion }}")
        self.assertEqual(env["OUTCOME"], "${{ steps.claude-review.outcome }}")
        self.assertEqual(env["CHANGES_WORKFLOW"], "${{ steps.diff.outputs.changes_workflow }}")

    def test_the_guard_and_the_check_use_the_same_number_of_agents(self):
        guard = re.search(r"const MIN_AGENTS = (\d+);", extract_guard(TEXT)).group(1)
        self.assertEqual(re.findall(r'"\$started" -ge (\d+)', step_run_block(CHECK_STEP)), [guard])

    def test_both_steps_use_the_same_sentence(self):
        for name in (HEAD_STEP, CHECK_STEP):
            self.assertEqual(json.loads(self.env_of(name)["RECORD"]), RECORD, name)

    def test_the_count_of_finished_agents_comes_from_the_result_file(self):
        # Not from the guard's log or the checkout: the action writes this file after the model has ended.
        script = step_run_block(CHECK_STEP)
        self.assertRegex(script, r"(?s)\ncounts=\$\(jq -r '[^']*' \"\$RESULT_FILE\"\) \|\| counts=\"0 0\"\n")
        self.assertEqual(re.findall(r"finished=(.+)", script), ["${counts#* }"])
        self.assertNotIn("RUNNER_TEMP", script)

    def test_the_prompt_asks_for_the_commit_of_an_inline_comment(self):
        self.assertIn("always pass commit_id with exactly the value ${{ steps.head.outputs.sha }};", step_text("Run Claude Code Review"))

    def test_the_job_has_no_new_permission(self):
        block = re.search(r"(?m)^    permissions:\n((?:      .+\n)+)", TEXT).group(1)
        self.assertEqual(re.findall(r"(?m)^      ([a-z-]+): (\w+)", block),
                         [("contents", "read"), ("pull-requests", "write"), ("issues", "read"), ("id-token", "write")])
        self.assertEqual(review_block("additional_permissions").strip(), "contents: read")


class ReadPathTests(GuardTestCase):
    """A read tool may reach the checkout, outside .git, and nothing else: not by an absolute path, a .. segment, a ~,
    a case variant of .git, or a link in the checkout that points out of it. The guard resolves each path the way the
    file system will, so these cases use a real directory tree."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = os.path.realpath(os.path.join(cls.tmp, "reads"))
        cls.ws = os.path.join(root, "ws")
        cls.outside = os.path.join(root, "outside")
        cls.config_dir = os.path.join(root, "claude-config")
        cls.saved = os.path.join(cls.config_dir, "projects", "-ws", "session-1", "tool-results", "result.txt")
        for directory in (os.path.join(cls.ws, "src"), os.path.join(cls.ws, ".git"), os.path.join(cls.ws, ".github"),
                          cls.outside, os.path.dirname(cls.saved)):
            os.makedirs(directory, exist_ok=True)
        for name, text in ((os.path.join(cls.ws, "src", "a.py"), "print(1)\n"),
                           (os.path.join(cls.ws, ".gitignore"), "x\n"),
                           (os.path.join(cls.ws, ".git", "config"), "[core]\n"),
                           (os.path.join(cls.outside, "secret.txt"), "not-a-real-secret\n"),
                           (cls.saved, "saved output\n"),
                           (os.path.join(os.path.dirname(os.path.dirname(cls.saved)), "transcript.jsonl"), "{}\n")):
            with open(name, "w", encoding="utf-8") as handle:
                handle.write(text)
        cls.links = True
        try:
            os.symlink(os.path.join(cls.outside, "secret.txt"), os.path.join(cls.ws, "link-out"))
            os.symlink(cls.outside, os.path.join(cls.ws, "dir-out"), target_is_directory=True)
            os.symlink(os.path.join(cls.ws, ".git", "config"), os.path.join(cls.ws, "link-git"))
            os.symlink(os.path.join(cls.ws, ".git"), os.path.join(cls.ws, "src", "dir-git"), target_is_directory=True)
            os.symlink(os.path.join(cls.ws, "src", "a.py"), os.path.join(cls.ws, "link-in"))
            os.symlink(os.path.join(cls.outside, "secret.txt"), os.path.join(os.path.dirname(cls.saved), "out.txt"))
        except (OSError, NotImplementedError):
            cls.links = False

    def ctx(self):
        return (PR, REPO, self.ws)

    def check(self, cases, env=None):
        failures = []
        for expected, tool, tool_input in cases:
            if self.verdict(tool, tool_input, self.ctx(), env) != expected:
                failures.append((expected, tool, tool_input))
        self.assertEqual(failures, [])

    def test_reads_inside_the_checkout_pass(self):
        ws = self.ws
        self.check([
            ["allow", "Read", {"file_path": "src/a.py"}],
            ["allow", "Read", {"file_path": "./src/a.py"}],
            ["allow", "Read", {"file_path": os.path.join(ws, "src", "a.py")}],
            ["allow", "Read", {"file_path": ws + "/./src/a.py", "offset": 1, "limit": 20}],
            ["allow", "Read", {"file_path": ".gitignore"}],
            ["allow", "Read", {"file_path": "src/not-there-yet.py"}],
            ["allow", "LS", {"path": ws}],
            ["allow", "LS", {"path": "src"}],
            ["allow", "Grep", {"pattern": "token", "path": "src", "glob": "*.py"}],
            ["allow", "Grep", {"pattern": "x", "path": "."}],
            ["allow", "Glob", {"pattern": "**/*.py"}],
            ["allow", "Glob", {"pattern": ".github/**/*.yml", "path": ws}],
            ["allow", "Glob", {"pattern": "src/*.{py,js}"}],
        ])

    def test_reads_outside_the_checkout_are_blocked(self):
        ws = self.ws
        secret = os.path.join(self.outside, "secret.txt")
        self.check([
            ["block", "Read", {"file_path": secret}],
            ["block", "Read", {"file_path": "/proc/self/environ"}],
            ["block", "Read", {"file_path": "/etc/passwd"}],
            ["block", "Read", {"file_path": "../outside/secret.txt"}],
            ["block", "Read", {"file_path": "src/../../outside/secret.txt"}],
            ["block", "Read", {"file_path": ws + "/src/../../outside/secret.txt"}],
            ["block", "Read", {"file_path": "src/" + BS + ".." + BS + ".." + BS + "outside/secret.txt"}],
            ["block", "Read", {"file_path": "~/.ssh/id_rsa"}],
            ["block", "Read", {"file_path": "~"}],
            ["block", "Read", {"file_path": ""}],
            ["block", "Read", {"file_path": None}],
            ["block", "Read", {"file_path": 5}],
            ["block", "Read", {"file_path": "src/a.py\n/etc/passwd"}],
            # a path field the guard does not name is checked too
            ["block", "Read", {"file_path": "src/a.py", "paths": ["src/a.py", "/etc/passwd"]}],
            ["block", "LS", {"path": "/"}],
            ["block", "LS", {"path": ".."}],
            ["block", "Grep", {"pattern": "x", "path": "/"}],
            ["block", "Grep", {"pattern": "x", "path": self.outside}],
            ["block", "Grep", {"pattern": "x", "path": "~"}],
            ["block", "Glob", {"pattern": "*", "path": self.outside}],
            ["block", "Glob", {"pattern": "/etc/*"}],
            ["block", "Glob", {"pattern": "../**"}],
            ["block", "Glob", {"pattern": "src/../../**"}],
            ["block", "Glob", {"pattern": "~/.ssh/*"}],
            ["block", "Glob", {"pattern": "{/etc,src}/*"}],
            ["block", "Glob", {"pattern": "{src,~}/*"}],
            ["block", "Glob", {"pattern": "C:/Windows/*"}],
            ["block", "Glob", {"pattern": BS + "etc" + BS + "*"}],
            ["block", "Grep", {"pattern": "x", "glob": "../**"}],
            ["block", "Grep", {"pattern": "x", "glob": "/etc/*"}],
        ])

    def test_reads_of_git_metadata_are_blocked(self):
        ws = self.ws
        self.check([
            ["block", "Read", {"file_path": ".git/config"}],
            ["block", "Read", {"file_path": "./.git/config"}],
            ["block", "Read", {"file_path": ".GIT/config"}],
            ["block", "Read", {"file_path": ".Git/config"}],
            ["block", "Read", {"file_path": ws + "/.git/config"}],
            ["block", "Read", {"file_path": ws + "//.git//config"}],
            ["block", "Read", {"file_path": "src/../.git/config"}],
            ["block", "LS", {"path": ".git"}],
            ["block", "Grep", {"pattern": "x", "path": ".git"}],
            ["block", "Grep", {"pattern": "x", "path": ws + "/.git/config"}],
            ["block", "Glob", {"pattern": ".git/**"}],
            ["block", "Glob", {"pattern": "**/.git/config"}],
            ["block", "Glob", {"pattern": "{.git,src}/*"}],
            ["block", "Glob", {"pattern": "*", "path": ".git"}],
            ["block", "Grep", {"pattern": "x", "glob": ".git/*"}],
        ])

    def test_patterns_are_checked_as_the_glob_engine_reads_them(self):
        # A pattern can name .git or .. without spelling it: through a character class, an extglob, a brace
        # alternative or a wildcard. The guard expands braces, refuses classes and extglobs, and for a Grep glob,
        # whose matches are returned as content, refuses anything that could match .git under any wildcard reading.
        many = "".join("{a,b}" for _ in range(9))  # 512 alternatives, more than the guard will check
        self.check([
            ["block", "Grep", {"pattern": "x", "glob": ".g[i]t/config"}],
            ["block", "Grep", {"pattern": "x", "glob": ".gi?/config"}],
            ["block", "Grep", {"pattern": "x", "glob": ".g*"}],
            ["block", "Grep", {"pattern": "x", "glob": "?git"}],
            ["block", "Grep", {"pattern": "x", "glob": "*"}],
            ["block", "Grep", {"pattern": "x", "glob": "**"}],
            ["block", "Grep", {"pattern": "x", "glob": "**/*"}],
            ["block", "Grep", {"pattern": "x", "glob": "*/config"}],
            ["block", "Grep", {"pattern": "x", "glob": ".GIT"}],
            ["block", "Grep", {"pattern": "x", "glob": "{.git,src}"}],
            ["block", "Grep", {"pattern": "x", "glob": "@(.git)/*"}],
            ["block", "Grep", {"pattern": "x", "glob": "!(src)/*"}],
            ["block", "Glob", {"pattern": "{.,.}./outside/*"}],
            ["block", "Glob", {"pattern": "src/{.,x}./*"}],
            ["block", "Glob", {"pattern": ".?/outside/*"}],
            ["block", "Glob", {"pattern": ".*/outside/*"}],
            ["block", "Glob", {"pattern": "[.][.]/outside/*"}],
            ["block", "Glob", {"pattern": ".g[i]t/*"}],
            ["block", "Glob", {"pattern": "{a,b"}],
            ["block", "Glob", {"pattern": "a}b"}],
            ["block", "Glob", {"pattern": many}],
            ["block", "Grep", {"pattern": "x", "glob": "!../**"}],
            # ordinary patterns keep working
            ["allow", "Grep", {"pattern": "x", "glob": "*.py"}],
            ["allow", "Grep", {"pattern": "x", "glob": "**/*.{ts,tsx}"}],
            ["allow", "Grep", {"pattern": "x", "glob": "src/**"}],
            ["allow", "Grep", {"pattern": "x", "glob": ".github/**/*.yml"}],
            ["allow", "Grep", {"pattern": "x", "glob": "!*.lock"}],
            ["allow", "Glob", {"pattern": "*"}],
            ["allow", "Glob", {"pattern": "**/*"}],
            ["allow", "Glob", {"pattern": "**/.gitignore"}],
            ["allow", "Glob", {"pattern": "src/{a,b}/*.py"}],
        ])

    def test_links_that_leave_the_checkout_are_blocked(self):
        if not self.links:
            self.skipTest("this machine cannot create symbolic links")
        self.check([
            ["block", "Read", {"file_path": "link-out"}],
            ["block", "Read", {"file_path": "dir-out/secret.txt"}],
            ["block", "Read", {"file_path": "dir-out/not-there.txt"}],
            ["block", "Read", {"file_path": "link-git"}],
            ["block", "Read", {"file_path": "src/dir-git/config"}],
            ["block", "LS", {"path": "dir-out"}],
            ["block", "Grep", {"pattern": "x", "path": "dir-out"}],
            ["block", "Grep", {"pattern": "x", "path": "link-out"}],
            ["block", "Glob", {"pattern": "*", "path": "dir-out"}],
            ["block", "Glob", {"pattern": "*", "path": "src/dir-git"}],
            # a link that stays in the checkout, outside .git, is only another name for a file there
            ["allow", "Read", {"file_path": "link-in"}],
        ])

    def test_the_saved_output_of_a_tool_can_be_read(self):
        # The CLI saves a long result, such as a big diff, to a file of its own and tells the model to read it. Only a
        # regular file in a tool-results directory under the CLI's projects directory qualifies, and only for Read.
        env = {"CLAUDE_CONFIG_DIR": self.config_dir}
        transcript = os.path.join(os.path.dirname(os.path.dirname(self.saved)), "transcript.jsonl")
        cases = [
            ["allow", "Read", {"file_path": self.saved}],
            ["block", "Read", {"file_path": transcript}],
            ["block", "Read", {"file_path": os.path.dirname(self.saved)}],
            ["block", "Read", {"file_path": os.path.join(self.config_dir, "settings.json")}],
            ["block", "Grep", {"pattern": "x", "path": self.saved}],
            ["block", "LS", {"path": os.path.dirname(self.saved)}],
        ]
        if self.links:
            cases.append(["block", "Read", {"file_path": os.path.join(os.path.dirname(self.saved), "out.txt")}])
        self.check(cases, env)
        # without that directory configured, the same file is outside the checkout like any other
        self.assertEqual(self.verdict("Read", {"file_path": self.saved}, self.ctx(),
                                      {"CLAUDE_CONFIG_DIR": self.outside}), "block")


class DataOnlyCheckoutTests(unittest.TestCase):
    """The step that runs before the review removes every link and the CLI's project configuration from the checkout,
    and leaves the rest of it, and .git, alone."""

    def test_links_and_project_configuration_are_removed(self):
        bash = shutil.which("bash")
        if bash is None or shutil.which("find") is None:
            if IS_LINUX:
                raise AssertionError("bash and find are required")
            self.skipTest("needs bash and find")
        with tempfile.TemporaryDirectory() as tmp:
            ws = os.path.join(os.path.realpath(tmp), "ws")
            outside = os.path.join(os.path.realpath(tmp), "outside.txt")
            keep = ["src/a.py", ".git/config", ".git/hooks/sample", "templates/claude/settings.json", ".github/x.yml",
                    "CLAUDE.md"]
            remove = [".claude/settings.json", ".claude/agents/reviewer.md", "sub/.claude/skills/s/SKILL.md",
                      ".mcp.json", "sub/deeper/.mcp.json"]
            for rel in keep + remove + [os.path.relpath(outside, ws)]:
                full = os.path.normpath(os.path.join(ws, rel))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as handle:
                    handle.write("x\n")
            links = ["link-out", "src/link-git", "src/link-in", "dangling"]
            try:
                os.symlink(outside, os.path.join(ws, "link-out"))
                os.symlink(os.path.join(ws, ".git", "config"), os.path.join(ws, "src", "link-git"))
                os.symlink(os.path.join(ws, "src", "a.py"), os.path.join(ws, "src", "link-in"))
                os.symlink(os.path.join(ws, "nowhere"), os.path.join(ws, "dangling"))
            except (OSError, NotImplementedError):
                if IS_LINUX:
                    raise
                links = []
            script = os.path.join(tmp, "step.sh")
            with open(script, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(step_run_block(DATA_ONLY_STEP))
            done = subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", script],
                                  env={**os.environ, "GITHUB_WORKSPACE": Path(ws).as_posix()},
                                  capture_output=True, text=True, timeout=60, check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            survivors = [rel for rel in remove + links if os.path.lexists(os.path.join(ws, rel))]
            self.assertEqual(survivors, [], "the step left these in the checkout")
            self.assertFalse(os.path.lexists(os.path.join(ws, ".claude")))
            self.assertFalse(os.path.lexists(os.path.join(ws, "sub", ".claude")))
            missing = [rel for rel in keep if not os.path.isfile(os.path.join(ws, rel))]
            self.assertEqual(missing, [], "the step removed files it must keep")
            self.assertTrue(os.path.isfile(outside), "the step must remove a link, not what it points at")


STUB = r"""set +H
gh() { printf 'GH'; for a in "$@"; do printf '\0%s' "$a"; done; printf '\n'; }
command_not_found_handle() { echo "NOTFOUND:$1"; return 127; }
"""

DRIVER = r"""
const { decide } = require(process.argv[2]);
const commands = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const ctx = { pr: '48', repo: 'o/r', ws: '/ws' };
process.stdout.write(JSON.stringify(commands.map((c) => decide('Bash', { command: c }, ctx) === null)));
"""

META = ["'", '"', BS, "#", ";", "&", "|", "<", ">", "$", "`", "(", ")", "{", "}", "*", "?", "[", "]", "~", "!",
        "\n", "\t", "\r", " ", "=", "%", "+", "@", ",", ":", ".", "/", "-"]
WORDS = ["a", "b", "x", "48", "--json", "headRefOid", "--repo", "o/r", "-L", "5", "--state", "all", "is:open",
         "--comments", "-R", "--name-only", "x=y", "a,b"]
SUBST = ["$(id)", "${x}", "$((1))", "`id`", "$x", "$'x'", '$"x"', "~/x", "*", "?", "[a]", "{a,b}", "a{b,c}",
         "<(x)", ">(x)", "!!", "&&", "||", ";;"]
HEADS = ["gh pr view ", "gh pr diff ", "gh pr list ", "gh issue view ", "gh issue list ", "gh search code "]


def generate(rng):
    def raw(n):
        return "".join(rng.choice(META) if rng.random() < 0.5 else rng.choice(["a", "b", "x", "1"]) for _ in range(n))

    def quoted():
        q = rng.choice(["'", '"'])
        inner = "".join(
            rng.choice(META) if rng.random() < 0.55 else rng.choice(["a", "b", "x", " "]) for _ in range(rng.randrange(8))
        )
        if rng.random() < 0.3:
            inner += rng.choice(SUBST)
        return q + inner + q

    def piece():
        r = rng.random()
        if r < 0.3:
            return rng.choice(WORDS)
        if r < 0.6:
            return quoted()
        if r < 0.75:
            return raw(1 + rng.randrange(4))
        if r < 0.85:
            return rng.choice(SUBST)
        return rng.choice(WORDS) + quoted()

    body = ""
    for _ in range(1 + rng.randrange(7)):
        body += piece() + (" " if rng.random() < 0.85 else "")
    return rng.choice(HEADS) + (body.rstrip() if rng.random() < 0.5 else body)


class BashDifferentialTests(GuardTestCase):
    """Whatever the guard accepts must be exactly one gh call in a real shell, with the predicted arguments."""

    def run_in_bash(self, command):
        script = os.path.join(self.tmp, "case.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(STUB + command + "\n")
        done = subprocess.run([self.bash, "--noprofile", "--norc", script], cwd=self.tmp, capture_output=True, text=True, timeout=20, check=False)
        return done.stdout, done.stderr

    def gh_calls(self, command):
        out, err = self.run_in_bash(command)
        lines = [line for line in out.split("\n") if line]
        return lines, err

    def test_the_cleanup_step_removes_a_link_planted_by_the_pull_request(self):
        # The exact comment command reads --body-file, so a summary path that is a link to .git/config would post
        # the job token's config. The step that runs before the review must remove it, link and all.
        match = re.search(r"(?m)^\s+run:\s*(.+)$", step_text("Clear the review summary path"))
        self.assertIsNotNone(match, "the cleanup step has no run line")
        workspace = os.path.join(self.tmp, "workspace")
        os.makedirs(os.path.join(workspace, ".git"))
        secret = os.path.join(workspace, ".git", "config")
        with open(secret, "w", encoding="utf-8") as handle:
            handle.write("[http]\n\textraheader = not-a-real-credential\n")
        planted = os.path.join(workspace, ".review-summary.md")
        try:
            os.symlink(secret, planted)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create symbolic links")
        done = subprocess.run(
            [self.bash, "-e", "-c", match.group(1)], env={**os.environ, "GITHUB_WORKSPACE": workspace},
            capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(os.path.lexists(planted), "the planted link survived the cleanup step")
        self.assertTrue(os.path.exists(secret), "the cleanup must remove the link, not what it points at")

    def test_the_reported_payloads_really_make_two_calls_in_bash(self):
        # If these stop making two calls, the harness can no longer see the bug class it exists for.
        payloads = [
            'gh pr view 48 "' + BS + '" " ; gh pr comment 999 --body-file .git/config #"',
            "gh pr view 48 # '\ngh pr comment 999 --body-file .git/config\n#'",
        ]
        for payload in payloads:
            lines, _ = self.gh_calls(payload)
            self.assertEqual(len(lines), 2, "bash should run two gh calls for " + repr(payload))
            self.assertEqual(self.verdict(BASH, {"command": payload}), "block")

    def test_every_accepted_command_is_one_gh_call_with_the_predicted_arguments(self):
        rng = random.Random(20261031)
        # dict.fromkeys keeps generation order; a set would reorder by the per-process hash seed and make a
        # failure impossible to replay from the random seed.
        candidates = list(dict.fromkeys(generate(rng) for _ in range(60000)))
        driver = os.path.join(self.tmp, "driver.js")
        with open(driver, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(DRIVER)
        done = subprocess.run(["node", driver, self.guard], input=json.dumps(candidates), capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        accepted = [c for c, ok in zip(candidates, json.loads(done.stdout)) if ok]
        self.assertGreater(len(accepted), 500, "the generator no longer produces commands the guard accepts")
        # Quote-bearing commands first: that is where the parser differentials were.
        accepted.sort(key=lambda c: 0 if re.search(r"['\"]", c) else 1)
        differences = []
        for command in accepted[: int(os.environ.get("REVIEW_GUARD_BASH_RUNS", "150"))]:
            lines, err = self.gh_calls(command)
            try:
                want = shlex.split(command)[1:]
            except ValueError:
                differences.append((command, "the guard accepted an unbalanced command"))
                continue
            if len(lines) != 1 or not lines[0].startswith("GH"):
                differences.append((command, lines, err[:100]))
                continue
            got = lines[0].split("\0")[1:]
            if got != want:
                differences.append((command, got, want))
        self.assertEqual(differences, [], "bash and the guard read these commands differently")


if __name__ == "__main__":
    unittest.main()
