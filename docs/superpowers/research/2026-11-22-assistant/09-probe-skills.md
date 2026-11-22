# 09 Probe: one plugin skill in an isolated headless run (2026-11-22)

CLI `2.1.319 (Claude Code)`. A scratch plugin `probeplug` (`.claude-plugin/plugin.json`, one skill `skills/probe-word/SKILL.md`: "answer with exactly PINEAPPLE-42", no script), run from an empty folder. Prompt: "What is the probe word? If you do not know, say UNKNOWN."

Common flags: `-p --model haiku --output-format stream-json --verbose --max-budget-usd 0.06 --permission-mode default --setting-sources "" --strict-mcp-config --mcp-config '{"mcpServers":{}}'`

| Run | Added flags | init `tools` | init `skills` | Answer | Cost |
|---|---|---|---|---|---|
| 1 | `--disable-slash-commands` | 26 built-ins, no `Skill` | `[]` | UNKNOWN (ran Bash `ls`) | $0.00923 |
| 2 | `--disable-slash-commands --plugin-dir <probeplug>` | same, no `Skill` | `[]`; `plugins` lists `probeplug@inline` | UNKNOWN | $0.00174 |
| 3 | `--plugin-dir <probeplug>` | 27, `Skill` included | `probeplug:probe-word` + 22 bundled skills (deep-research, schedule, loop, update-config, code-review, claude-api…) | called `Skill {"skill":"probeplug:probe-word"}` → **PINEAPPLE-42** | $0.00251 |
| 4 | `--tools "" --plugin-dir <probeplug>` | `[]` | same 23 | UNKNOWN, no tool call | $0.00101 |

Sum: **$0.0145**. All VERIFIED (run files in the session scratchpad, `probe-skills/run1-4.jsonl`). Every run also listed four `@builtin` plugins (cc-plugin-agents-md, -telemetry, -privacy, -plugin-authoring) and `slash_commands` mirrored `skills` (plus ~35 built-in commands in runs 3-4).

## Answers

**(a)** Yes. A `--plugin-dir` folder loads under `--setting-sources ""` (`plugins` lists it, `source: probeplug@inline`). VERIFIED (runs 2-4).

**(b)** `--disable-slash-commands` keeps its skill out: it empties `skills` and removes the `Skill` tool. Without it the skill is listed and used. VERIFIED (runs 2, 3). Dropping it does not let in only the whitelisted skill: 22 bundled skills come in too, whatever `--setting-sources` says. VERIFIED (run 3).

**(c)** The model invokes a skill through the built-in tool `Skill`. `--tools ""` removes it: the skill is still listed in `skills` but cannot be used (run 4 answered UNKNOWN with no tool). VERIFIED. That `--tools "Skill"` would restore only that one tool: INFERRED from the `--tools` docs, not run.

**(d)** For a whitelisted no-script skill to reach the kept-open assistant, Factotum would have to: drop `--disable-slash-commands`, pass `--plugin-dir` to a per-run folder holding only that skill, pass `--tools "Skill"` instead of `--tools ""`, and let `kept_init_ok` accept the one name `Skill` beside `mcp__factotum__*` (today any non-`mcp__factotum__` tool ends the process). INFERRED. Newly allowed: the model could load the instructions of any listed skill, including the 22 bundled ones and the built-in commands the docs say `Skill` can run (`/init`, `/security-review`), into a context that also holds strangers' words; it still could not run Bash or edit files with only `Skill` and the Factotum tools. INFERRED. To hold it to the whitelist, the start check should also compare init's `skills` with the expected set, and the run would need deny rules such as `--disallowedTools "Skill(deep-research)"` per bundled skill: not tested whether those work or remove names from `skills`.

**(e)** Documented, not tested:
- `Skill(name)` / `Skill(name *)` allow and deny rules; `disable-model-invocation: true` removes a skill from context (https://code.claude.com/docs/en/skills).
- A skill's `allowed-tools` grants permission without prompting but "does not restrict which tools are available"; whether it can add a tool `--tools` removed is not said (same page).
- `Skill` "Can prompt for skills that set `allowed-tools`, `disallowed-tools`, or `hooks`" (https://code.claude.com/docs/en/tools-reference); a prompt in a headless run would stall or deny.
- In `-p`, a forked skill's result is waited for; `CLAUDE_CODE_SYNC_SKILLS=1` syncs user skills (skills page).
- `--plugin-dir` accepts a `.zip` or a folder of plugins (https://code.claude.com/docs/en/cli-reference). A plugin may also carry hooks and MCP servers; `--strict-mcp-config` skips a plugin's MCP servers (cli-reference), its hooks were not tested.
