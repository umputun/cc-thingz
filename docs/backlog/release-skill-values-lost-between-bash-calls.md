---
worth: yes
where: plugins/release-tools/skills/new/SKILL.md
added: 2026-12-19
---
# the release skill passes values between steps in shell variables that do not survive a Bash call

The workflow captures values with `var=$(...)` in one fenced block and reads them in a later one:
`$platform` from Step 2 in Step 6, `$new_version` from Step 5 in Step 5's own tag guard and in Steps 7-9,
`$changelog` from Step 7's detection block in its commit block, `$notes` from Step 6 in Step 9. The Bash
tool starts a fresh shell for each call, so a variable set in one call is unset in the next (probed: set
in one call, `${v:-<unset>}` in the next prints `<unset>`). A successful assignment prints nothing, so the
agent does not even see the value it would have to substitute by hand.

A failing capture is visible: `v=$(cmd)` reports the command's exit code and stderr to the agent. But a
guard that reads an unset variable can pass silently. Step 5's existing-tag guard run on its own with
`new_version` unset checks `refs/tags/`, which never exists, so it exits 0 and the "tag already exists"
abort never fires. Test 12f sets `new_version` itself, so it does not catch this.

The plugin also ships two conventions: `plugins/release-tools/skills/last-tag/SKILL.md` says to avoid
`$()` in the Bash tool and run sequential steps, while `new` is built on `$()` captures.

The defect is agreed; the fix has more than one defensible shape: print each value and have the agent
substitute it literally, as `last-tag` does; run each capture and the blocks that read it in one Bash
call; or have guards refuse an empty value.

Split out of the release-skill abort item when its Step 3 dirty-tree guard was fixed.
