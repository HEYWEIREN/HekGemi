# ADR 0007: daemon-owned product services

## Decision

终端、自动化、浏览器、扩展、子 Agent、Review、Memory 和可观测性都由 HekGemi app-server/daemon 持有。CLI、React/Tauri 和 VS Code 只消费版本化 JSON-RPC，不创建客户端私有 Agent 状态。

子 Agent 使用独立 Thread；写型子 Agent 和定时任务优先使用独立 Git worktree。Computer Use 保持 Experimental，Memory 必须由用户显式同意写入。OpenTelemetry 默认不记录 prompt。

## Rationale

该结构沿用 Codex App Server 的多客户端状态所有权、Codex subagents 的独立上下文/权限继承，以及 Codex sandbox 对审批与执行边界分离的原则：

- [Codex App Server](https://learn.chatgpt.com/docs/app-server)
- [Codex Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [Codex Sandbox](https://learn.chatgpt.com/docs/sandboxing)
- [Codex CLI commands](https://learn.chatgpt.com/docs/developer-commands?surface=cli)

本地定时任务和 opt-in Memory 是 HekGemi-specific：它们不依赖 OpenAI SaaS 控制面，数据只保存在 `HEKGEMI_HOME`。

