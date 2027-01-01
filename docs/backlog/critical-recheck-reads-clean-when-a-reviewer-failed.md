---
worth: later
where: plugins/planning/skills/exec/references/prompts/review.md
added: 2027-01-01
---
# the critical re-check reads as clean when a reviewer could not review

In critical mode the playbook prints `Critical re-check: clean` when neither agent reported a CRITICAL or
MAJOR finding. An agent that could not read the diff, for example because a command was denied, reports none
either. So a re-check where one of the two reviewers saw nothing counts as clean, in the repeats of review
phase 1 and in phase 4, although step 7 of `skills/exec/SKILL.md` asks for zero issues from all agents.

The fix has two parts. The playbook prints the clean line only when both agents completed their review, names
an incomplete one separately, and keeps the findings of the other. The caller then must not count that phase
as passed in the final line of step 13. Deferred because someone has to decide first what the run does with an
incomplete review: start that agent again, go on and report it, or stop.

Surfaced reviewing PR #76, which did not introduce it.
