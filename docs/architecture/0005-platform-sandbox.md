# ADR 0005: One policy boundary for every child process

## Decision

HekGemi will expose `read-only`, `workspace-write` and `danger-full-access` profiles through one platform sandbox interface. Linux/WSL uses bubblewrap, macOS uses Seatbelt, and Windows uses restricted tokens plus Job Objects. A missing backend is an explicit degraded state, never a silent full-access fallback.

## Rationale

The [Codex sandbox documentation](https://learn.chatgpt.com/docs/sandboxing) treats sandbox policy and approval policy as separate controls. Approval may authorize a proposed operation, but it must not widen the process boundary beyond the active sandbox profile.

## Consequences

- Shell, Git, package managers, hooks, skills and MCP child processes share the same backend.
- Project configuration cannot silently enable full access.
- This ADR records the target boundary; current sandbox code remains Beta until P3 security tests pass.
