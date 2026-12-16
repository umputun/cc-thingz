#!/usr/bin/env python3
"""check-plugin-paths.py - verify that ${CLAUDE_PLUGIN_ROOT} paths in plugin files exist.

scans every .md and .json file under plugins/<name>/ for ${CLAUDE_PLUGIN_ROOT}/<path> (also the
quoted "${CLAUDE_PLUGIN_ROOT}"/<path> and unbraced $CLAUDE_PLUGIN_ROOT/<path> forms) and checks that
<path> exists inside plugins/<name>/. a moved script leaves such a reference pointing nowhere, and
nothing else fails until the skill or hook runs on a user's machine. a path that leaves the plugin
directory fails too: each plugin is installed on its own, so a sibling plugin is not there.

usage:
    check-plugin-paths.py [root]     check tree (default: current directory)
    check-plugin-paths.py --test     run unit tests
"""

import re
import sys
from pathlib import Path

# the optional quote, escaped or not, covers "${CLAUDE_PLUGIN_ROOT}"/<path> in markdown and json
REF_RE = re.compile(r'\$(?:\{CLAUDE_PLUGIN_ROOT\}|CLAUDE_PLUGIN_ROOT\b)(?:\\?")?/([A-Za-z0-9_./-]+)')
# one full stop ending a sentence, never the second dot of a ".." segment
FULL_STOP_RE = re.compile(r"(?<!\.)\.$")


def find_refs(content: str) -> list[tuple[int, str]]:
    """return (line number, path relative to the plugin root) for every reference in content."""
    refs = []
    for lineno, line in enumerate(content.splitlines(), 1):
        for m in REF_RE.finditer(line):
            refs.append((lineno, FULL_STOP_RE.sub("", m.group(1))))
    return refs


def check_tree(root: str = ".") -> list[tuple[str, int, str]]:
    """check every plugin under root/plugins. returns (file, line, missing path) triples."""
    failures = []
    plugins = Path(root) / "plugins"
    for plugin in sorted(p.resolve() for p in plugins.iterdir() if p.is_dir()):
        for path in sorted(plugin.rglob("*")):
            if path.suffix not in (".md", ".json") or not path.is_file():
                continue
            for lineno, rel in find_refs(path.read_text()):
                # existence is checked on the path as written: resolve() drops a missing "old/.."
                target = plugin / rel
                if not target.exists() or not target.resolve().is_relative_to(plugin):
                    failures.append((str(path), lineno, rel))
    return failures


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--test":
        run_tests()
        return 0

    failures = check_tree(argv[0] if argv else ".")
    for path, lineno, rel in failures:
        print(f"FAIL: {path}:{lineno}: ${{CLAUDE_PLUGIN_ROOT}}/{rel} does not exist inside the plugin")
    if failures:
        return 1
    print("all ${CLAUDE_PLUGIN_ROOT} paths resolve")
    return 0


def run_tests() -> None:
    import tempfile
    import unittest

    class TestFindRefs(unittest.TestCase):
        def test_command_line(self) -> None:
            content = "run:\n\nsh ${CLAUDE_PLUGIN_ROOT}/skills/new/scripts/calc-version.sh minor\n"
            self.assertEqual(find_refs(content), [(3, "skills/new/scripts/calc-version.sh")])

        def test_quoted_and_backticked(self) -> None:
            content = '"python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hook.py" and `${CLAUDE_PLUGIN_ROOT}/a/b.md`'
            self.assertEqual(find_refs(content), [(1, "scripts/hook.py"), (1, "a/b.md")])

        def test_trailing_full_stop(self) -> None:
            self.assertEqual(find_refs("see ${CLAUDE_PLUGIN_ROOT}/references/rules.md."), [(1, "references/rules.md")])

        def test_quoted_variable(self) -> None:
            content = '"${CLAUDE_PLUGIN_ROOT}"/scripts/a.sh and "command": "\\"${CLAUDE_PLUGIN_ROOT}\\"/scripts/b.sh"'
            self.assertEqual(find_refs(content), [(1, "scripts/a.sh"), (1, "scripts/b.sh")])

        def test_unbraced_variable(self) -> None:
            content = 'sh $CLAUDE_PLUGIN_ROOT/scripts/run.sh "$CLAUDE_PLUGIN_ROOT"/scripts/b.sh $CLAUDE_PLUGIN_ROOTS/x.sh'
            self.assertEqual(find_refs(content), [(1, "scripts/run.sh"), (1, "scripts/b.sh")])

        def test_parent_segment_kept(self) -> None:
            self.assertEqual(find_refs("cd ${CLAUDE_PLUGIN_ROOT}/.."), [(1, "..")])

        def test_bare_variable_ignored(self) -> None:
            self.assertEqual(find_refs("use `${CLAUDE_PLUGIN_ROOT}` for path resolution"), [])

    class TestCheckTree(unittest.TestCase):
        def write(self, root: str, rel: str, content: str) -> None:
            path = Path(root) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)

        def test_resolving_refs_pass(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/tools/scripts/run.sh", "")
                self.write(root, "plugins/tools/skills/x/SKILL.md", "sh ${CLAUDE_PLUGIN_ROOT}/scripts/run.sh\n")
                self.write(root, "plugins/tools/hooks/hooks.json", '{"command": "sh ${CLAUDE_PLUGIN_ROOT}/scripts/run.sh"}\n')
                self.assertEqual(check_tree(root), [])

        def test_moved_script_reported(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/tools/skills/new/scripts/run.sh", "")
                self.write(root, "plugins/tools/skills/new/SKILL.md", "x\nsh ${CLAUDE_PLUGIN_ROOT}/skills/old/scripts/run.sh\n")
                failures = check_tree(root)
                self.assertEqual(len(failures), 1)
                self.assertTrue(failures[0][0].endswith("SKILL.md"))
                self.assertEqual(failures[0][1:], (2, "skills/old/scripts/run.sh"))

        def test_broken_hook_command_reported(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/tools/hooks/hooks.json", '{"command": "sh ${CLAUDE_PLUGIN_ROOT}/hooks/gone.sh"}\n')
                self.assertEqual([f[2] for f in check_tree(root)], ["hooks/gone.sh"])

        def test_resolves_against_own_plugin(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/one/scripts/run.sh", "")
                self.write(root, "plugins/two/SKILL.md", "sh ${CLAUDE_PLUGIN_ROOT}/scripts/run.sh\n")
                self.assertEqual([f[2] for f in check_tree(root)], ["scripts/run.sh"])

        def test_sibling_plugin_reported(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/one/scripts/run.sh", "")
                self.write(root, "plugins/two/SKILL.md", "sh ${CLAUDE_PLUGIN_ROOT}/../one/scripts/run.sh\n")
                self.assertEqual([f[2] for f in check_tree(root)], ["../one/scripts/run.sh"])

        def test_missing_directory_before_parent_reported(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/one/run.sh", "")
                self.write(root, "plugins/one/SKILL.md", "sh ${CLAUDE_PLUGIN_ROOT}/old/../run.sh\n")
                self.assertEqual([f[2] for f in check_tree(root)], ["old/../run.sh"])

        def test_parent_of_plugin_reported(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/one/SKILL.md", "see ${CLAUDE_PLUGIN_ROOT}/..\n")
                self.assertEqual([f[2] for f in check_tree(root)], [".."])

        def test_other_file_types_ignored(self) -> None:
            with tempfile.TemporaryDirectory() as root:
                self.write(root, "plugins/tools/scripts/run.sh", "sh ${CLAUDE_PLUGIN_ROOT}/scripts/gone.sh\n")
                self.assertEqual(check_tree(root), [])

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for tc in [TestFindRefs, TestCheckTree]:
        suite.addTests(loader.loadTestsFromTestCase(tc))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
