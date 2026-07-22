# ADR 0004: Native Responses path with capability-limited adapters

## Decision

Native OpenAI Responses semantics are the canonical model contract. Provider adapters must declare streaming, parallel tool call and server-side continuation capabilities. Unsupported capabilities are rejected rather than emulated invisibly. Local replay with instructions sent on every request is the fallback.

## Rationale

The [Responses conversation-state guide](https://developers.openai.com/api/docs/guides/conversation-state) distinguishes stateless history replay, `previous_response_id` chaining and durable Conversation state. They have different retention and recovery behavior and cannot safely be treated as equivalent.

## Consequences

- Local-first operation defaults to `store=false`.
- Server-side continuation is opt-in and falls back to complete local history when unavailable.
- Raw output items, usage and incomplete status remain part of the canonical adapter result.
