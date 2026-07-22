# ADR 0003: Staged Agents SDK runtime migration

## Decision

Thread, Turn, Item, persistence and sandbox ownership remain HekGemi responsibilities. The current reusable `CodexAgent.run_turn()` loop is the compatibility bridge. OpenAI Agents SDK Runner, approvals, hooks and handoffs will replace that loop behind `TurnExecutor` without changing the app-server protocol or stored domain model.

## Rationale

OpenAI's [Agents SDK migration architecture](https://developers.openai.com/cookbook/examples/agents_sdk/migrate-from-claude-agent-sdk/readme#what-you-migrate) separates agent orchestration, session continuation, paused-run state and sandbox execution. Keeping those boundaries explicit prevents an SDK session object from becoming a second Thread store.

## Consequences

- `TurnExecutor` is the migration seam and clients do not depend on either implementation.
- Agents SDK integration is not marked complete until approval pause/resume and handoff tests pass.
- Existing Responses live smoke remains the regression baseline during migration.
