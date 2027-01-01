#!/bin/bash
# exercise the review and completion commands documented by the exec skill

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

python3 - "$REPO_ROOT" <<'PY'
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(sys.argv.pop())
EXEC = ROOT / "plugins/planning/skills/exec"
SKILL = (EXEC / "SKILL.md").read_text()
STATS = (EXEC / "references/prompts/stats.md").read_text()


class ExecWorkflowTests(unittest.TestCase):
    def test_each_fixer_reports_uncommitted_paths(self):
        for step in (7, 8, 9):
            with self.subTest(step=step):
                section = SKILL.split(f"### Step {step}.", 1)[1].split("\n### Step ", 1)[0]
                spawn = section.index("**Spawn a fixer agent**")
                after = re.search(
                    r"^\d+\. \*\*(?:After fixer returns|Report fixer results to user)\*\*[^\n]*",
                    section, re.MULTILINE,
                )
                self.assertIsNotNone(after, "No post-fixer step found")
                self.assertGreater(after.start(), spawn)
                instruction = after.group()
                for expected in (
                    "vcs=$(bash ${CLAUDE_PLUGIN_ROOT}/skills/exec/scripts/detect-vcs.sh)",
                    "`git status --porcelain` for `git`",
                    "`hg status` for `hg`",
                    "If output is non-empty",
                    "every reported path",
                    "uncommitted changes are absent from the committed branch diff",
                    "report-only: do not retry, abort, or commit leftovers",
                ):
                    self.assertIn(expected, instruction)

    def test_each_fixer_description_has_a_stats_group(self):
        for step, marker, description, group in (
            (7, "**Spawn a fixer agent**", "Fixer for phase 1", "Review phase 1 fixer"),
            (8, "**Spawn a fixer agent**", "Fixer - smells", "Smells fixer"),
            (9, "**Spawn a fixer agent**", "Fixer - external review", "Review phase 3 external review fixer"),
            (10, "Same fixer flow", "Fixer for phase 4", "Review phase 4 fixer"),
        ):
            with self.subTest(step=step):
                section = SKILL.split(f"### Step {step}.", 1)[1].split("\n### Step ", 1)[0]
                instruction = next(line for line in section.splitlines() if marker in line)
                self.assertIn(f'`description: "{description}"`', instruction)
                self.assertRegex(STATS, rf'(?m)^- .*"{re.escape(description)}".* → {re.escape(group)}$')

    def test_worktree_branch_keeps_unpushed_plan(self):
        with tempfile.TemporaryDirectory() as work:
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            repo = Path(work) / "repo"

            def git(*args, cwd=repo):
                return subprocess.run(
                    ["git", *args], cwd=cwd, env=env, check=True,
                    capture_output=True, text=True,
                ).stdout.strip()

            git("init", "-q", "--bare", "-b", "main", "origin.git", cwd=work)
            git("init", "-q", "-b", "main", "repo", cwd=work)
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            git("remote", "add", "origin", f"{work}/origin.git")
            git("commit", "-q", "--allow-empty", "-m", "Initial")
            git("push", "-q", "origin", "main")
            (repo / "plan.md").write_text("### Task 1: x\n")
            git("add", "plan.md")
            git("commit", "-qm", "Add plan")
            start = git("rev-parse", "HEAD")
            worktree = repo / ".claude/worktrees/feature"
            git("worktree", "add", "-q", "-b", "worktree-feature", str(worktree), "origin/main")

            section = SKILL.split("### Step 2.", 1)[1].split("\n### Step ", 1)[0]
            instruction = next(line for line in section.splitlines() if line.startswith("4. "))
            commands = re.findall(r"`(git -C <worktree_path> [^`]*)`", instruction)
            self.assertTrue(commands, "No branch command found")
            for command in commands:
                for name, value in (
                    ("<worktree_path>", shlex.quote(str(worktree))), ("<name>", "feature"), ("<start_commit>", start),
                ):
                    command = command.replace(name, value)
                git(*shlex.split(command)[1:])

            self.assertTrue((worktree / "plan.md").exists())
            self.assertEqual(git("branch", "--show-current", cwd=worktree), "feature")
            self.assertEqual(git("branch", "--show-current"), "main")
            self.assertEqual(git("branch", "--list", "worktree-feature"), "")

    def test_external_review_includes_committed_fixes(self):
        with tempfile.TemporaryDirectory() as work:
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

            def git(*args):
                return subprocess.run(
                    ["git", *args], cwd=work, env=env, check=True,
                    capture_output=True, text=True,
                ).stdout

            git("init", "-q", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            source = Path(work) / "code.txt"
            source.write_text("before\n")
            git("add", "code.txt")
            git("commit", "-qm", "Initial")
            git("switch", "-qc", "task")
            source.write_text("fixed\n")
            git("commit", "-qam", "Fix review finding")
            self.assertEqual(git("status", "--porcelain"), "")

            instruction = next(
                line for line in SKILL.splitlines()
                if line.startswith("1. **Resolve the review prompt**")
            )
            prompt = (EXEC / "references/prompts/codex-review.md").read_text()
            for name, text in (("exec skill", instruction), ("review prompt", prompt)):
                commands = re.findall(r"`(git diff[^`]*)`", text)
                self.assertTrue(commands, f"No review command found in {name}")
                for command in commands:
                    with self.subTest(source=name, command=command):
                        args = shlex.split(command.replace("DEFAULT_BRANCH", "main"))
                        self.assertIn("+fixed\n", git(*args[1:]))

    def test_completion_collects_timestamped_and_plain_decisions(self):
        with tempfile.TemporaryDirectory() as work:
            progress = Path(work) / "progress.txt"
            append = ["bash", str(EXEC / "scripts/append-progress.sh"), str(progress)]
            subprocess.run([*append, "task 1: completed"], check=True)
            for marker in ("decision", "deviation"):
                subprocess.run([*append, f"[{marker}] task 1: timestamped"], check=True)
            subprocess.run(
                append,
                input=(
                    "[decision] task 2: plain\n[deviation] task 2: plain\n"
                    "Review finding: quoted [decision] and [deviation] markers.\n"
                ),
                text=True, check=True,
            )
            expression = re.search(r"grep -E '([^']*decision[^']*)'", SKILL)
            self.assertIsNotNone(expression, "No completion collector found")
            result = subprocess.run(
                ["grep", "-E", expression.group(1), str(progress)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            entries = [
                re.sub(r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] ", "", line)
                for line in result.stdout.splitlines()
            ]
            self.assertEqual(entries, [
                "[decision] task 1: timestamped",
                "[deviation] task 1: timestamped",
                "[decision] task 2: plain",
                "[deviation] task 2: plain",
            ])


unittest.main(verbosity=2)
PY
