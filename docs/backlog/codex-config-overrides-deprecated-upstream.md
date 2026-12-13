---
worth: later
where: plugins/planning/skills/exec/scripts/run-codex.sh
added: 2026-12-13
---
# remaining codex -c overrides are deprecated upstream

Codex deprecated `-c`/`--config` and limited it to legacy keys (openai/codex#65357). Codex-cli 0.177
already rejects non-legacy keys, which broke ask-codex and the `/exec` codex review until PR #64 dropped
`stream_idle_timeout_ms`. Two overrides still use `-c`: `run-codex.sh` passes `-c model=$CODEX_MODEL`
(when set) and `-c model_reasoning_effort=xhigh`, and ask-codex's SKILL.md passes
`-c model_reasoning_effort="xhigh"` (it already picks the model with `--model`). Both run on 0.177.4 with
no warning. A codex release that removes the legacy keys breaks both tools before codex starts, the same
way. Fix when codex offers the replacement: `--model` for the model in `run-codex.sh`, and whatever
dedicated flag or `config.toml` route codex provides for reasoning effort. `CODEX_NO_OVERRIDES` and its
README row follow whatever the overrides become.
