# Planning Plugin Usage

The planning plugin has four components: make (plan creation), exec (autonomous execution), plan-review (quality review agent), and external-plan-review (sends a plan to the external review tool).

## Make — `/planning:make`

### Triggers
- `/planning:make <description>` — create an implementation plan
- invoked automatically by brainstorm when user picks "Write plan"

### Workflow
1. **Step 0** — parses intent (feature, bug fix, refactor, migration) and explores codebase for context
2. **Step 1** — asks focused questions one at a time: goal, scope, constraints, testing approach, title
3. **Step 1.5** — proposes 2-3 implementation approaches with trade-offs (skipped if obvious)
4. **Step 2** — creates plan file at `docs/plans/yyyymmdd-<task-name>.md`
5. **Step 3** — offers next steps: interactive review, auto review (plan-review agent or external reviewer), implement, or done

### Examples
```
/planning:make add user authentication
/planning:make fix the race condition in the connection pool
/planning:make refactor the middleware stack
/planning:make add my Go testing rules to user-level planning rules
```

### Plan File Structure
- Overview, Context, Development Approach, Testing Strategy
- Implementation Steps with `### Task N:` sections
- Each task has `**Files:**` block and `[ ]` checkboxes
- Progress tracking with `[x]`, `➕`, `⚠️` markers

## Exec — `/planning:exec`

### Triggers
- `/planning:exec [plan-file]` — execute a plan autonomously
- "exec", "execute plan", "run plan"

### Workflow
1. Resolves plan file (from argument or picks from `docs/plans/`)
2. Asks about worktree isolation (worktree vs current directory)
3. Creates a feature branch
4. Executes tasks sequentially — one subagent per task, commits after each
5. Runs multi-phase review: comprehensive (iteration 1) then critical re-check loop → code smells → external review → critical-only
6. Optional finalize: rebase and squash commits
7. Stats summary: aggregate per-phase tokens/duration + git diff stats and report

### Configuration
Set via `userConfig` in plugin.json (prompted at install):

| Key | Default | Description |
|-----|---------|-------------|
| `external_review_cmd` | *(empty — falls back to codex)* | external review tool command, for code review in exec and plan review in make; prompt appended as final argv, findings on stdout |
| `task_retries` | `1` | retries for failed tasks |
| `review_iterations` | `5` | max fix-and-recheck cycles |
| `external_review_iterations` | `10` | max external review iterations |
| `finalize_enabled` | `true` | run rebase + squash phase |
| `subagent_model` | *(empty — Claude Code's default subagent model)* | model for all exec subagents: `opus`, `sonnet`, `haiku` or `fable` |
| `plans_dir` | `docs/plans` | directory for plan files |

### Customization
Prompts and agent definitions use a three-layer override chain:
1. Project: `.claude/exec-plan/prompts/` and `.claude/exec-plan/agents/`
2. User: `$CLAUDE_PLUGIN_DATA/prompts/` and `$CLAUDE_PLUGIN_DATA/agents/`
3. Bundled defaults

Nothing is copied anywhere automatically. Installs before planning 3.10.0 did seed `$CLAUDE_PLUGIN_DATA` with
copies of every bundled prompt and agent — those copies still shadow the bundled defaults and no longer track
upgrades. If you never customized anything in `$CLAUDE_PLUGIN_DATA/prompts/` or `$CLAUDE_PLUGIN_DATA/agents/`,
you can delete both directories. Otherwise, remove only copies you know are untouched and keep anything you're
unsure about.

To customize a file, copy it into an override path first with the `customize-file.sh` helper. The runnable commands,
and what an override commits you to, are in the **Customization** paragraph of the project README:
https://github.com/umputun/cc-thingz#planning — kept there because both plugin paths have to be spelled out
literally, and only the README carries that form. That paragraph is authoritative; do not restate it here.

### Customization patterns

- *Route review fanout to named specialists.* Override `prompts/review.md` to launch named subagents (`qa-expert`, `code-quality`, `go-test-expert`, `implementation-reviewer`, `documentation`) instead of `general-purpose`.
- *Delegate to an existing skill.* Override a prompt or agent file to read another skill's `SKILL.md` and follow it inline. Examples: `agents/smells.txt` → `/smells` skill; `prompts/finalizer.md` → `/rebase-commits` skill.

### Subagent constraint

A subagent may not have the Agent tool: whether it can spawn other subagents depends on the Claude Code version and on `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`. `prompts/review.md` is therefore read by the main session orchestrator (as a playbook), not given to a subagent. The 5-specialist fanout runs directly from the main session. Leaf-work prompts (`task.md`, `fixer.md`, `finalizer.md`, `codex-review.md`, `agents/smells.txt`) can be subagent prompts because they don't need to spawn further. Any custom override needing parallel fanout must follow the same playbook pattern.

## Plan-Review — agent

### Triggers
- launched by make's "Auto review" option when the user picks "Plan-review agent"
- usable as `subagent_type: "planning:plan-review"` in Agent tool calls

### What It Checks
- problem definition and solution correctness
- scope creep and over-engineering
- testing requirements and coverage
- task granularity and ordering
- convention adherence (via CLAUDE.md and custom rules)

### Output
Structured report with severity-rated findings:
- Critical Issues, Important Issues, Minor Issues
- Over-Engineering Concerns
- Testing Coverage Assessment
- Verdict: APPROVE or NEEDS REVISION

## External-Plan-Review — agent

### Triggers
- launched by make's "Auto review" option when the user picks "External reviewer"

### What It Does
- sends the plan to `external_review_cmd`, or codex when unset, through exec's `run-external-review.sh`
- the reviewer reads the plan, CLAUDE.md and the code it names, and reports wrong assumptions, missing steps, over-engineering and ordering problems
- one pass; make shows each finding with Claude's assessment and revises the plan for the ones the user selects

### Output
A status line (`N findings`, `no issues found`, `skipped`, or `failed`) and the findings verbatim.

## Interactive Review

After creating a plan, make offers interactive review via:
- **revdiff** (if installed) — TUI with syntax highlighting and line-level annotations
- **plan-annotate.py** (fallback) — opens plan in `$EDITOR` via terminal overlay

Both loop until the user quits without annotations.
