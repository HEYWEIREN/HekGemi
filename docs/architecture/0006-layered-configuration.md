# ADR 0006: Trusted layered TOML configuration

## Decision

HekGemi configuration uses TOML with this precedence: CLI overrides, trusted project config, profile, user, system, defaults. Project configuration is ignored until the workspace is explicitly trusted and cannot override provider, authentication or telemetry host settings. HekGemi uses `~/.hekgemi` by default and never shares `~/.codex` implicitly.

## Rationale

The [Codex configuration guide](https://learn.chatgpt.com/docs/config-file/config-basic) uses layered user and project configuration while treating project trust as a security boundary. HekGemi follows that model without coupling its state directory to Codex.

## Consequences

- `hekgemi trust` is the explicit project-config gate.
- Every loaded snapshot records its source paths for diagnostics.
- Legacy YAML remains limited to `mini`; new product commands use TOML only.
