---
worth: later
where: plugins/planning/skills/exec/SKILL.md
added: 2027-01-01
---
# exec accepts a task as complete although its commit failed

A task subagent sets its checkboxes in the plan, then calls `stage-and-commit.sh` (`prompts/task.md`, step 3).
When that commit fails, for example on a pre-commit hook or on signing, or when the run is interrupted between
the two, the checkboxes stay set and the code stays uncommitted. Step 6 of the skill reads only the checkboxes,
so it starts the next task. A later run that resumes the worktree skips the task for the same reason.

The committed branch diff omits that code, so reviewers can miss it. Later commits are limited to the files they
list, so they need not include it either. The branch can ship without the task.

The next task can commit the checkboxes of both tasks through the shared plan file and leave the source files of
the first one uncommitted. So committed checkboxes alone do not prove that the code of a task was committed.

Agreed behavior: retry, then stop. A task counts as complete only when its changes are committed. Otherwise it
goes through the existing retries (`task_retries`), and the run stops and reports the failure when they are used
up. The retry has to be told that the work is done and only the commit failed, since the plan has no open
checkbox left for it, and it has to commit the files of that task before the next one starts. A
resumed run needs the same check before it skips a task. It has to work in hg repositories too.

An earlier item for this was dropped in e2bc6a3 because that behavior was not decided. Surfaced again reviewing
PR #77, which did not introduce it.
