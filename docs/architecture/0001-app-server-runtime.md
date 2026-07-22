# ADR 0001: App-server-owned thread runtime

## Decision

HekGemi clients are stateless views over one local app server. The app server owns canonical Thread, Turn and Item state, persists SQLite metadata plus JSONL rollouts, and exposes versioned JSON-RPC methods.

The initial transport is JSONL over stdio. WebSocket and Unix socket transports must use the same dispatcher and event contracts rather than introduce a second backend API.

## Rationale

OpenAI's [Codex App Server](https://learn.chatgpt.com/docs/app-server#api-overview) separates thread lifecycle, turn lifecycle, stored items and client notifications. Using the same boundary lets CLI, desktop and IDE clients share one runtime and prevents the existing Web RunManager from becoming a competing state machine.

## Consequences

- New product work uses Thread/Turn/Item instead of `role=exit` control messages.
- Legacy `mini` remains isolated until the new runtime reaches its smoke-test baseline.
- Client-specific state may cache server data, but it is never authoritative.
