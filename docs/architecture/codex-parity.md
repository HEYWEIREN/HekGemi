# Codex local-product parity

本矩阵按“功能路径存在即可”的标准记录；硬化、性能和视觉复刻不作为完成前置条件。

| Capability | OpenAI maturity | HekGemi status | Evidence / limitation |
|---|---|---|---|
| Thread/Turn/Item、恢复、分叉、压缩 | Stable | Functional (automated verified) | SQLite + JSONL、canonical event lifecycle、cursor replay、连续 Turn |
| App-server transports and replay | Stable | Functional | stdio、Unix socket、WebSocket、JSON-RPC 2.0 |
| Native Responses and state modes | Stable | Functional | HTTP/SSE、stateless、previous response、Conversation fallback |
| Sandbox and approvals | Stable | Functional with platform fallback | 三档权限、once/turn/thread、进程树取消；无 bwrap/Seatbelt 时明确 degraded |
| Layered TOML and workspace trust | Stable | Functional | system/user/profile/trusted project/CLI，可解释来源 |
| AGENTS.md、Hooks、Skills | Stable/Beta | Functional | 每 Turn 刷新、五类 Hooks、渐进读取 SKILL.md |
| MCP and Plugins | Stable/Beta | Functional baseline | stdio/Streamable HTTP、tools、状态、本地插件；完整 OAuth UI 未复刻 |
| CLI TUI | Stable | Beta (automated verified) | ID-keyed transcript、流式 reducer、恢复/审批/diff/status、共享命令元数据；live provider 人工 smoke pending |
| React/Web client | Stable | Functional (automated verified) | `/api/rpc` + canonical SSE，共享事件夹具和 cursor reducer；live provider 人工 smoke pending |
| Tauri desktop | Stable | Beta | 本地 daemon + React 包装；签名安装包留给发布流水线 |
| VS Code extension | Stable | Beta | 同一 RPC、选区/文件/诊断上下文、Review/权限/中断 |
| Git、Review、worktrees | Stable | Functional | diff/stage/unstage/revert/commit/push、结构化 finding |
| Subagents | Stable/Beta | Functional | 独立 child Thread、6 个/深度 1、写 Agent 独立 worktree |
| Background terminal and automations | Beta | Functional | PTY、stdin/resize/terminate、持久定时任务和默认 worktree |
| Browser automation | Beta | Functional when Playwright is installed | 导航、交互、截图、content、console、network |
| Attachments and view_image | Stable/Beta | Functional baseline | 文本/文件/图片输入，workspace 内图片读取 |
| Computer Use | Experimental | Experimental | 显式开关和敏感动作确认，默认关闭 |
| Local preference Memory | HekGemi-specific | Beta | 仅显式同意写入，不作为外部事实来源 |
| OpenTelemetry and doctor | Stable practice | Functional | 可选 spans；配置/凭据/沙箱/Git/MCP/DB/Thread 诊断 |

“Functional”不表示与 Codex 内部实现一致，也不表示已经完成长时间 soak、全平台硬化或企业控制面。
