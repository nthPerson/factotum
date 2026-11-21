# The kept-open Claude process (Review aloud, stage 0, task 0.1)

Measured 2026-11-20 on mf-pc (WSL2), `claude` 2.1.319, model alias `sonnet` (answered as `claude-sonnet-5-5`),
one process kept open for the whole session with Factotum's stdio MCP server attached, on a backup-API copy of
the database. Script: `probe/kept_open.py`. One run, no rerun.

## The command

```
claude -p --model sonnet --input-format stream-json --output-format stream-json --verbose
  --max-budget-usd 1.00 --permission-mode default --setting-sources "" --disable-slash-commands
  --strict-mcp-config --mcp-config '{"mcpServers":{"factotum":{"command":"/home/robert/factotum/.venv/bin/python",
    "args":["-m","factotum","mcp"],"env":{"FACTOTUM_DB":"<copy>","FACTOTUM_CONFIG":"/home/robert/factotum/config/factotum.yaml",
    "PYTHONPATH":"<worktree>"}}}}'
  --tools "" --allowedTools mcp__factotum__review_start,…review_next,…review_more,…review_status,…review_decide,…review_undo,
    …tasks_query,…tasks_search,…task_get
  --disallowedTools mcp__factotum__review_apply,…apply_changes,…stage_changes,…mail_draft_new,…mail_draft_reply
```

One addition to the brief's line: `--disallowedTools` for the five writing tools, so they are not even in the
model's list (28 tool schemas were built instead of 33). The CLI accepted every flag. No `FACTOTUM_RUN_DIR`, so the
server ran as a skill server with a writer (its stderr line, from a check with the same environment:
`factotum mcp: 33 tools, db <the copy>, skill (may stage)`). The CLI does not pass the MCP server's stderr on;
the copy is proven by the four tray rows `review_decide` wrote there (origin `skill`) and none in the live tray.

## The turns

Times are from the write of the user line. "text" = first assistant text block; "result" = the `result` event;
"dur" = the event's own `duration_ms`. Tokens are the event's `usage` (in / cache read / cache write / out).
Cost is `total_cost_usd` as reported.

| # | turn | text ms | result ms | dur ms | num_turns | tool | tokens in / cr / cw / out | total_cost_usd | init events |
|---|---|---|---|---|---|---|---|---|---|
| 1 | first, review_start | 2481 | 2493 | 1800 | 2 | review_start | 4 / 10389 / 11252 / 115 | 0.0475 | 1 |
| 2 | ok | 636 | 646 | 638 | 1 | - | 2 / 11252 / 121 / 4 | 0.0491 | 1 |
| 3 | ok | 549 | 559 | 556 | 1 | - | 2 / 11345 / 71 / 4 | 0.0506 | 1 |
| 4 | ok | 535 | 543 | 541 | 1 | - | 2 / 11388 / 71 / 4 | 0.0520 | 1 |
| 5 | "what else…" | 1828 | 1832 | 1830 | 2 | review_more | 4 / 22937 / 243 / 132 | 0.0566 | 1 |
| 6 | "Keep it." | 1680 | 1695 | 1693 | 2 | review_decide (`keep_all` on a group): `status: "staged"` | 4 / 23430 / 322 / 139 | 0.0617 | 1 |
| 7a | count to 30 (t=0) | 684 | 694 | 691 | 1 | - | 2 / 11996 / 75 / 61 | 0.0638 | 1 |
| 7b | "Stop…" (written at t=+300 ms) | 1219* | 1228* | 530 | 1 | - | 2 / 12043 / 136 / 5 | 0.0656 | 1 |
| 8-27 | ok ×20 | 500-741 | 509-751 | 507-749 | 1 | - | 2 / 12148→13015 / 69-78 / 4 | 0.0672 → 0.0977 (+0.0016 each) | 1 each |
| 28 | ok after 10 min idle | 784 | 797 | 783 | 1 | - | 2 / 13058 / 74 / 4 | 0.0993 | 1 |

\* from the write of the first message (7a).

Process start: the `system/init` event came 0.75 s after spawn, reporting `factotum: connected`. Turn 1 (2.5 s from
the write) includes that start.

## In one line each

- **Median no-tool turn: 543 ms** to the result (n = 23, min 509, max 751; first text ~10 ms earlier).
  **Gate: PASS, the median no-tool turn is well under 4 seconds** (about one seventh of it).
- **A turn with one tool call: 1.7 to 1.8 s** (review_more 1832 ms, review_decide 1695 ms): two model calls, about
  twice the cached prompt read.
- **First turn: 2.5 s** from spawn-and-write, with a tool call (review_start) and the process and MCP server start in it.
- **After ten minutes idle: 797 ms**, still a cache hit (cache read 13058, write 74). The CLI writes its prompt
  cache with the **one-hour** TTL (`ephemeral_1h_input_tokens`; `ephemeral_5m` is 0 on every turn), so a ten-minute
  pause costs nothing extra. An idle over an hour was not measured; expect one cache write of ~13k tokens then.
- **Cumulative or per turn:** `total_cost_usd`, `modelUsage` and `duration_api_ms` are **cumulative for the
  process**; `usage`, `num_turns`, `duration_ms` and `ttft_ms` are **per turn**. Each `result` also carries
  **`model_usage_since_last_result`**: per model, the tokens and `costUSD` of this turn alone, and the deltas of
  `total_cost_usd` equal its cost sum on every turn. An aloud turn's row is therefore either the difference of
  `total_cost_usd` or the sum of `model_usage_since_last_result[*].costUSD`.
- **A side call to Haiku on the first turn:** `modelUsage` lists `claude-haiku-5-5` (1185 in, 272 out, 256
  thinking, $0.00025) beside Sonnet on turn 1 only, which `usage` does not include (usage is Sonnet's 115 out). On
  that first event Haiku has **more output tokens than Sonnet**, so a rule "the model is the `modelUsage` key with
  the most output tokens" picks Haiku on the fixture. Choose the model by cost (`costUSD`) or by `usage`'s match,
  not by output tokens.
- **A message written mid-turn is queued**: the count turn finished in full (1 to 30, its own `result`), then the
  "Stop" line ran as its own turn (a fresh `system/init`, its own `result` 534 ms later). Not merged, not
  interleaved, no error, not dropped. `queued_turn_count` said 0 on both results. Caveat: the count turn took only
  0.7 s, so "Stop" arrived before the first text; a long tool turn was not interrupted this way, and nothing
  suggests the CLI would cut a running turn short. To replace a sentence the builder must kill or ignore, not send.
- **A `system/init` event comes before every turn** (29 for 29 turns), each reporting the MCP server connected.
  It is not a new process: one MCP server process (one skill run directory) served all three tool calls.
- **The budget:** the session spent $0.0993 of the $1.00 `--max-budget-usd`, so whether reaching it ends the process
  or only the turn was **not measured**. Since `total_cost_usd` is cumulative, the budget is presumably checked
  against the process's total; a long session would need a budget sized for the session, not the turn.
- **Steady-state cost: $0.0016 per no-tool turn** (~12-13k cached tokens read at Sonnet's cache-read price, 70-130
  written), ~$0.005 per one-tool turn; the first turn's $0.047 is mostly the 11k-token cache write. The cached
  prompt grows ~46 tokens per short turn.
- **How the process ends:** closing stdin ends it in 366 ms with **exit code 0**, no event after the last `result`.

## Not measured

- What `--max-budget-usd` does when reached (never reached).
- A mid-turn message during a long turn or during a tool call.
- An idle over the one-hour cache lifetime.
- Latency on the owner's phone path (this is the process alone, on mf-pc).
