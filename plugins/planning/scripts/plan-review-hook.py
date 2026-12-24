#!/usr/bin/env python3
"""plan-review-hook.py - PreToolUse hook for ExitPlanMode.

intercepts ExitPlanMode and opens plan for user review. uses revdiff if
installed (syntax-highlighted TUI with line annotations), falls back to
plan-annotate.py ($EDITOR with unified diff) if not.

hook receives JSON on stdin with the plan content in tool_input.plan field.
returns PreToolUse hook JSON response with permissionDecision:
  - "ask"  → no changes/annotations, proceed to normal confirmation
  - "deny" → feedback found, sent as denial reason

requirements:
  - revdiff (preferred) or $EDITOR (fallback)
  - revdiff path: agterm, tmux, zellij, herdr, orca, kitty, wezterm, kaku,
    cmux, ghostty, iTerm2, or emacs vterm
  - $EDITOR fallback (plan-annotate.py): agterm, tmux, kitty, or wezterm

usage:
    plan-review-hook.py            run as the ExitPlanMode hook, event JSON on stdin
    plan-review-hook.py --test     run unit tests
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def read_plan_from_stdin() -> str:
    """read plan content from hook event JSON on stdin."""
    raw = sys.stdin.read()
    if not raw.strip():
        return ""
    try:
        event = json.loads(raw)
        return event.get("tool_input", {}).get("plan", "")
    except json.JSONDecodeError:
        return ""


def make_response(decision: str, reason: str = "") -> None:
    """output PreToolUse hook response and exit with appropriate code.
    deny: plain text to stderr + exit 2 (Claude Code blocks the tool and shows the text).
    ask/allow: JSON to stdout + exit 0."""
    if decision == "deny":
        print(reason, file=sys.stderr)
        sys.exit(2)
    resp: dict = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
        }
    }
    if reason:
        resp["hookSpecificOutput"]["permissionDecisionReason"] = reason
    print(json.dumps(resp, indent=2))


def try_revdiff(plan_content: str, plugin_root: str) -> str | None:
    """try reviewing plan with revdiff. returns annotations or None if revdiff unavailable."""
    if not shutil.which("revdiff"):
        return None

    launcher = Path(plugin_root) / "scripts" / "launch-plan-review.sh"
    if not launcher.exists():
        return None

    # write plan to temp file
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", prefix="plan-review-", delete=False
    ) as tmp:
        tmp.write(plan_content)
        tmp_path = Path(tmp.name)

    try:
        result = subprocess.run(
            [str(launcher), str(tmp_path)],
            capture_output=True, text=True, timeout=345600,
            env={**os.environ},
        )
        annotations = result.stdout.strip()
        if not annotations:
            return ""
        return (
            "user reviewed the plan in revdiff and added annotations. "
            "each annotation references a specific line and contains the user's feedback.\n\n"
            f"{annotations}\n\n"
            "adjust the plan to address each annotation, then call ExitPlanMode again."
        )
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> None:
    if sys.argv[1:] == ["--test"]:
        run_tests()
        return

    plan_content = read_plan_from_stdin()
    if not plan_content:
        make_response("ask", "no plan content in hook event")
        return

    # skip interactive review entirely when disabled (e.g. claude /remote-control, where
    # a host terminal overlay would be invisible to the remote client and block the
    # session). falls through to the normal ExitPlanMode confirmation, which the remote
    # client can see and act on. covers both revdiff and the plan-annotate.py fallback.
    if os.environ.get("PLANNING_DISABLE_REVDIFF"):
        make_response("ask", "plan review disabled via PLANNING_DISABLE_REVDIFF")
        return

    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT", "")
    if not plugin_root:
        make_response("ask", "CLAUDE_PLUGIN_ROOT not set")
        return

    # try revdiff first
    result = try_revdiff(plan_content, plugin_root)
    if result is not None:
        if not result:
            make_response("ask", "plan reviewed, no annotations")
        else:
            make_response("deny", result)
        return

    # fall back to plan-annotate.py — it handles its own editor overlay and diffing.
    # since we already consumed stdin, we need to re-feed the JSON to it.
    annotate_script = Path(plugin_root) / "scripts" / "plan-annotate.py"
    if not annotate_script.exists():
        make_response("ask", "no review tool available (revdiff not installed, plan-annotate.py not found)")
        return

    stdin_data = json.dumps({"tool_input": {"plan": plan_content}})
    fallback = subprocess.run(
        [sys.executable, str(annotate_script)],
        input=stdin_data, capture_output=True, text=True, timeout=345600,
        env={**os.environ},
    )

    # plan-annotate.py outputs the hook JSON response directly
    output = fallback.stdout.strip()
    if output:
        print(output)
    else:
        make_response("ask", "plan reviewed, no changes")


def run_tests() -> None:
    """run embedded unit tests."""
    import contextlib
    import io
    import unittest
    from unittest import mock

    plan = "# Plan\n- task 1\n"

    class TestHook(unittest.TestCase):
        def setUp(self) -> None:
            root = tempfile.TemporaryDirectory()
            self.addCleanup(root.cleanup)
            self.root = root.name
            self.launcher = Path(root.name) / "scripts" / "launch-plan-review.sh"
            self.annotate = Path(root.name) / "scripts" / "plan-annotate.py"
            self.launcher.parent.mkdir()
            self.launcher.touch()
            self.annotate.touch()

        def run_hook(
            self, revdiff: bool, stdout: str = "", returncode: int = 0, env: dict[str, str] | None = None
        ) -> tuple[int, str, str]:
            self.commands: list[list[str]] = []
            self.stdin = ""
            self.plan_file = Path()
            self.plan_seen = ""

            def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                self.commands.append(cmd)
                self.stdin = str(kwargs.get("input", ""))
                if cmd[0] == str(self.launcher):
                    self.plan_file = Path(cmd[1])
                    self.plan_seen = self.plan_file.read_text()
                return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

            clean = {k: v for k, v in os.environ.items() if k != "PLANNING_DISABLE_REVDIFF"}
            event = json.dumps({"tool_input": {"plan": plan}})
            code, out, err = 0, io.StringIO(), io.StringIO()
            with mock.patch.dict(os.environ, {**clean, "CLAUDE_PLUGIN_ROOT": self.root, **(env or {})}, clear=True), \
                    mock.patch("sys.argv", ["plan-review-hook.py"]), \
                    mock.patch("sys.stdin", io.StringIO(event)), \
                    mock.patch("shutil.which", return_value="/usr/bin/revdiff" if revdiff else None), \
                    mock.patch("subprocess.run", side_effect=fake_run), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    main()
                except SystemExit as e:
                    code = int(e.code or 0)
            return code, out.getvalue(), err.getvalue()

        def assert_ask(self, code: int, out: str) -> None:
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

        def test_disabled_review_asks_without_running_a_tool(self) -> None:
            code, out, _ = self.run_hook(revdiff=True, env={"PLANNING_DISABLE_REVDIFF": "1"})
            self.assert_ask(code, out)
            self.assertEqual(self.commands, [])

        def test_annotations_block_with_text_on_stderr(self) -> None:
            code, out, err = self.run_hook(revdiff=True, stdout="## plan.md:2\nuse JWT\n")
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn("## plan.md:2\nuse JWT", err)

        def test_no_annotations_asks(self) -> None:
            code, out, _ = self.run_hook(revdiff=True)
            self.assert_ask(code, out)
            self.assertEqual(self.commands, [[str(self.launcher), str(self.plan_file)]])

        def test_failed_launcher_asks_without_editor_fallback(self) -> None:
            code, out, _ = self.run_hook(revdiff=True, returncode=1)
            self.assert_ask(code, out)
            self.assertEqual(self.commands, [[str(self.launcher), str(self.plan_file)]])

        def test_launcher_gets_plan_in_temp_file_removed_after(self) -> None:
            self.run_hook(revdiff=True)
            self.assertEqual(self.plan_seen, plan)
            self.assertFalse(self.plan_file.exists())

        def test_no_revdiff_passes_editor_response_through(self) -> None:
            response = json.dumps({"hookSpecificOutput": {"permissionDecision": "deny"}})
            code, out, _ = self.run_hook(revdiff=False, stdout=response)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out), json.loads(response))
            self.assertEqual(self.commands, [[sys.executable, str(self.annotate)]])
            self.assertEqual(json.loads(self.stdin), {"tool_input": {"plan": plan}})

        def test_no_revdiff_and_empty_editor_output_asks(self) -> None:
            code, out, _ = self.run_hook(revdiff=False)
            self.assert_ask(code, out)
            self.assertEqual(self.commands, [[sys.executable, str(self.annotate)]])

    suite = unittest.TestLoader().loadTestsFromTestCase(TestHook)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\r\033[K", end="")
        sys.exit(130)
