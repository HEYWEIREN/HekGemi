# ADR 0002: SQLite metadata with append-only rollouts

## Decision

SQLite stores queryable thread and turn metadata. Each thread also has an append-only JSONL rollout containing canonical events. Side-effect lifecycle events are flushed before and after tool execution; recovery interrupts unfinished turns and never automatically replays unfinished tools.

## Rationale

The [Codex App Server](https://learn.chatgpt.com/docs/app-server#api-overview) exposes SQLite-backed thread metadata and persisted thread items. OpenAI's [Agents SDK migration guidance](https://developers.openai.com/cookbook/examples/agents_sdk/migrate-from-claude-agent-sdk/readme#what-you-migrate) also distinguishes conversation continuation, paused-run resume and sandbox-session resume. Treating them as separate concerns avoids confusing transcript recovery with permission to repeat a side effect.

## Consequences

- Rollouts are auditable and SQLite indexes can be reconciled from them.
- A partial final JSONL line can be ignored; corruption in the middle is fatal.
- Credentials and full process environments are never persisted.
