---
worth: maybe
where: plugins/release-tools/skills/new/SKILL.md
added: 2026-12-19
---
# the release skill passes values between steps in shell variables that do not survive a Bash call

The workflow captures each value with `var=$(...)` in one step and reads it in a later one: `$platform`
from Step 2 in Step 6, `$new_version` from Step 5 in Steps 7-9, `$notes` from Step 6 in Step 9. The Bash
tool starts a fresh shell for each call, so a variable set in one call is unset in the next (probed: set
in one call, `${v:-<unset>}` in the next prints `<unset>`). A successful assignment prints nothing, so the
agent does not even see the value it would have to substitute by hand.

Failures are not the problem: a failing `v=$(cmd)` reports the command's exit code and stderr to the
agent, so the abort instructions in the skill work.

The plugin also ships two conventions: `plugins/release-tools/skills/last-tag/SKILL.md` says to avoid
`$()` in the Bash tool and run sequential steps, while `new` is built on `$()` captures.

Open design question, more than one defensible answer: print each value and have the agent substitute
it literally, as `last-tag` does; run the dependent steps in one Bash call; or keep the captures and
re-derive values where they are used.

Split out of the release-skill abort item when its Step 3 dirty-tree guard was fixed.
