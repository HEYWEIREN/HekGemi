# HekGemi 向完整 Codex 本地产品体验对齐计划

> 日期：2026-07-20  
> 目标：将 HekGemi 建设为本地优先、具备 CLI、桌面与 IDE 多表面体验的完整编码 Agent 产品。

> 实施状态（2026-07-21）：P1–P9 已按“功能优先、最小必要验证”的口径完成可运行基线。平台安全硬化、签名发布、完整 OAuth UI、长期 soak 和像素级复刻属于后续增强，不再作为功能阶段阻塞项。详见《HekGemi Codex 对齐实施状态》和 `docs/architecture/codex-parity.md`。

## 一、目标与架构决策

HekGemi 将覆盖交互式 CLI TUI、React/Tauri 桌面应用、VS Code 扩展、持久线程、连续 Turn、恢复、分叉、压缩、归档、目标跟踪、Responses API、工具调用、审批、跨平台沙箱、AGENTS.md、Skills、Hooks、Plugins、MCP、连接器、子 Agent、工作树、Review、后台终端、定时任务、浏览器自动化、多模态附件、实验性 Computer Use、统一 daemon、配置、事件协议、存储和可观测性。

不建设 OpenAI 账号计费、企业多租户、RBAC、云端托管 VM 和跨设备同步等 SaaS 控制面。

采用以下决策：

- 核心采用自研 Python 内核，但协议和领域模型对齐 Codex App Server V2。
- 使用 OpenAI Agents SDK 组织 Runner、Tools、Handoffs、Guardrails、Approvals 和 Hooks；HekGemi 负责 Thread/Turn/Item、存储、沙箱和客户端协议。
- 原生 OpenAI Responses HTTP/SSE/WebSocket 为一等路径；LiteLLM/OpenAI-compatible 作为能力受限的 provider adapter。
- 新公共命令使用 `hekgemi`；旧 `mini` 路径只保留为基线回归。
- 新配置使用 TOML 分层体系；旧 YAML 只供 legacy `mini` 使用。
- `HEKGEMI_HOME` 默认为 `~/.hekgemi`，避免覆盖真实 Codex 的 `~/.codex`。
- CLI、桌面和 IDE 都通过同一 app-server 协议工作，不直接持有 Agent 状态。

每项核心架构变更必须提交 ADR，并引用对应 OpenAI 官方设计依据：

- [Codex App Server API](https://learn.chatgpt.com/docs/app-server)
- [OpenAI Agents SDK 迁移架构](https://developers.openai.com/cookbook/examples/agents_sdk/migrate-from-claude-agent-sdk/readme#what-you-migrate)
- [Responses API Conversation State](https://developers.openai.com/api/docs/guides/conversation-state)
- [Codex Sandbox](https://learn.chatgpt.com/docs/sandboxing)
- [Codex Config](https://learn.chatgpt.com/docs/config-file/config-basic)
- [Codex Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [Codex CLI Commands](https://learn.chatgpt.com/docs/developer-commands?surface=cli)

## 二、目标架构与公共接口

```mermaid
flowchart LR
    CLI["CLI TUI"] --> RPC["HekGemi App Server"]
    Desktop["React / Tauri"] --> RPC
    IDE["VS Code Extension"] --> RPC
    RPC --> Threads["Thread Manager"]
    Threads --> Runtime["Agent Runtime"]
    Runtime --> Context["Context / Compaction"]
    Runtime --> Tools["Tool Gateway"]
    Runtime --> Agents["Subagent Manager"]
    Runtime --> Models["Model Provider Layer"]
    Tools --> Policy["Approval / Policy"]
    Policy --> Sandbox["Platform Sandbox"]
    Sandbox --> Env["Local / WSL / Worktree"]
    Threads --> Store["SQLite Metadata + JSONL Rollouts"]
    Runtime --> Events["Canonical Item Events"]
    Events --> RPC
```

### 领域模型

- `Thread`：UUIDv7、名称、cwd、状态、目标、模型、权限、Git/worktree、父子关系和归档信息。
- `Turn`：UUIDv7、`running/completed/interrupted/failed/limited` 状态、usage、错误和最终答复。
- `Item`：用户消息、assistant message、reasoning、tool call/output、command、file change、approval、review finding、agent activity、compaction 和 error 的联合类型。
- `EnvironmentSession`：shell、cwd、sandbox、进程、PTY、网络策略和工作树。
- `WorldState`：system instructions、AGENTS.md、配置来源、Skills、MCP、Git、当前目标和时间等可重建上下文。
- 新内核删除 `role=exit` 控制流；最终答复使用 assistant item，Turn 状态单独持久化。

### App Server

提供 JSON-RPC 2.0，支持 `stdio://`、WebSocket 和 Unix socket：

- Thread：`thread/start`、`thread/resume`、`thread/read`、`thread/list`、`thread/fork`、`thread/name/set`、`thread/goal/*`、`thread/archive`、`thread/unarchive`、`thread/delete`、`thread/compact/start`。
- Turn：`turn/start`、`turn/steer`、`turn/interrupt`。
- Review：`review/start`。
- Terminal：`command/exec`、`command/exec/write`、`command/exec/resize`、`command/exec/terminate`、后台终端查询与停止。
- 扩展：`skills/list`、`hooks/list`、`plugin/*`、`mcpServerStatus/list`、`mcpServer/tool/call`。
- 配置：`config/read`、`config/value/write`、`config/batchWrite`。
- 所有通知带线程内单调序号和 UUIDv7 event ID；重连采用 at-least-once 投递，客户端按 event ID 去重。
- 同一 Thread 同时最多一个活动 Turn；多客户端可订阅，但不能并发启动 Turn。
- 非 loopback WebSocket 必须配置 bearer token，默认只监听本机。

### 存储

- SQLite 保存线程、Turn、索引、配置快照、usage、Git 元数据和 schema version。
- JSONL rollout 保存不可变 Item、审批和运行事件，并作为审计与恢复依据。
- 副作用工具执行前写 `tool_started`，执行后立即写 `tool_completed` 并 fsync。
- 恢复时未完成工具标记为 `unknown/interrupted`，绝不自动重放。
- SQLite 索引可从 JSONL 重建，提供迁移、完整性检查和损坏尾行恢复。
- API key、Authorization、完整环境变量和敏感工具参数不得进入 rollout。

## 三、实施路线图

### P0：冻结基线与建立对齐规范

- 整理当前修改，保留一次性 Responses smoke 基线。
- 修复全量测试环境，确保非 live Python、前端测试和构建全绿。
- 建立 `codex-parity.md`，跟踪官方 Stable/Beta/Experimental 本地能力。
- 建立 app-server、Agents SDK、存储、沙箱、配置和模型 adapter ADR。
- 未接入默认运行路径的 MCP、多 Agent、后台任务不得标记为已完成。

验收：干净工作树、全绿 CI、架构 ADR 和能力矩阵可追溯。

### P1：Thread/Turn/Item 内核与 App Server

- 重写单次 `CodexAgent.run()` 为可重复执行的 Thread Runtime。
- 实现 ThreadManager、TurnRunner、canonical Item 事件和 RPC server。
- 实现持久化、恢复、分叉、归档、删除、命名和目标管理。
- 将 Web RunManager 降为客户端适配层，不维护第二套状态机。
- 保留 legacy `mini -t`，新功能从 `hekgemi`/app-server 进入。

验收：同一 Thread 连续完成 100 个 Turn；重启三次后继续；各持久化边界强杀不重复副作用；CLI 与 Web 客户端看到相同事件序列。

### P2：模型运行时、上下文和压缩

> 功能优先解释：OpenAI Agents SDK 是推荐实现手段，不是产品功能本身。如果 HekGemi 自有 `TurnExecutor` 已提供等价的工具循环、审批、hooks、checkpoint 和 handoff 扩展接口，不为形式对齐强制替换。原生 Responses HTTP/SSE、完整状态和可靠 fallback 可用后即可推进后续阶段；模型 WebSocket transport 属于可选优化，不阻塞 P2。

- 原生接入 OpenAI Responses HTTP/SSE/WebSocket，完整保留 output items、usage、reasoning summary/encrypted content 和 incomplete 状态。
- 默认 `store=false` 本地重放；端点支持时启用 `previous_response_id` 或 Conversation。
- 服务端状态不可用时回退到本地完整历史，并重新发送 instructions。
- 使用 Agents SDK Runner 执行工具循环、暂停审批、恢复 RunState、hooks 和 handoffs。
- 为兼容端点实现 Model adapter 和能力注册表。
- 压缩按 Item group 处理，system、AGENTS.md、WorldState、未完成 Turn 和 tool call/output 永不拆分。
- 区分 Turn、Thread 和全局 usage/step/time/cost 限制。

验收：Native OpenAI 与兼容端点通过三轮上下文测试；parallel tools 不丢失；压缩保留规则和决策；大上下文可自动压缩继续。

### P3：真正的沙箱、审批与取消

- 实现 `read-only`、`workspace-write`、`danger-full-access`。
- Linux/WSL 使用 bubblewrap，macOS 使用 Seatbelt，Windows 使用受限令牌/Job Object；降级必须警告。
- 所有 shell、Git、包管理器和工具子进程经过同一 sandbox backend。
- 默认保护 `.git`、`.hekgemi`、`.codex` 和 `.agents`。
- 增加环境变量过滤、网络默认关闭、域名/方法 allowlist、私网与 loopback 防护。
- 审批支持单次、当前 Turn、当前 Thread 和拒绝，持久化范围及来源。
- 使用进程组/Job Object 中断命令，审批等待和模型流可取消。
- auto-reviewer 只能审查审批，不能扩大 sandbox。

验收：沙箱逃逸和 secret 泄露测试阻断；取消后 Thread 回到 idle；Full access 必须二次确认。

### P4：配置、AGENTS.md 与扩展基础

- 配置优先级：CLI override > 受信任项目 `.hekgemi/config.toml` > profile > 用户 > 系统 > 默认值。
- 项目配置只在 workspace 被信任后加载，不能覆盖 provider、auth、telemetry 等宿主设置。
- AGENTS.md 按仓库根到 cwd 层级加载，变化后刷新 WorldState。
- Hooks 支持 PreToolUse、PostToolUse、TurnStart、TurnComplete、ApprovalRequested。
- Skills 渐进披露，脚本执行经过审批和沙箱。
- MCP 支持 stdio、Streamable HTTP、资源、prompts、tools、OAuth、elicitation、重连和健康状态。
- Plugins 打包 Skills、Hooks、MCP、命令和资源，先支持本地与 Git marketplace。
- 提供 `hekgemi import codex`，但不直接共用 `~/.codex`。

### P5：CLI TUI

使用 Textual 构建连接 app-server 的交互客户端，支持流式输出、Composer、审批 overlay、线程和子 Agent 面板、状态栏、diff，以及 `/model`、`/plan`、`/permissions`、`/compact`、`/status`、`/diff`、`/resume`、`/fork`、`/review`、`/agent`、`/mcp`、`/skills`、`/plugins`、`/ps`、`/stop`、`/exit` 等命令。提供 `hekgemi exec --json`、`resume`、`fork`、`review`、`archive`、`doctor`、`app-server` 非交互命令。

### P6：桌面/Web 与 IDE

- React 改为纯 app-server 客户端，并通过 Tauri 提供桌面封装。
- 桌面端实现线程搜索、重命名、固定、归档、分叉、附件、审批、diff、Review、终端、子 Agent 和扩展管理。
- VS Code 扩展连接同一 daemon，支持选区、当前文件、诊断和打开标签上下文。
- 同一 Thread 可在 CLI、桌面和 IDE 间切换，一个客户端启动 Turn 时其他客户端订阅或 steer。

### P7：Git、Review、工作树和多 Agent

- Thread 可使用当前 checkout 或独立 worktree。
- 支持分支、stage、unstage、revert、diff 和 handoff；commit/push 显式授权。
- Review 使用独立 reviewer，输出结构化 finding。
- 子 Agent 使用独立 Thread，继承 sandbox/approval，默认最大 6 个线程、深度 1。
- 写型子 Agent 默认使用独立 worktree，主 Agent 只接收摘要和引用。

### P8：后台任务、浏览器与本地自动化

- 后台终端支持 PTY、输出、stdin、resize、terminate 和通知。
- 本地 daemon 调度定时任务，默认独立 worktree，不自动提升权限。
- 浏览器使用 Playwright/CDP，提供导航、输入、截图、console、network 和标注。
- 登录、支付、删除和表单提交始终确认，浏览内容视为不可信输入。
- 支持文本、图片、文件和 `view_image`；Computer Use 默认关闭并标记 Experimental。
- 本地 Memory 仅保存用户明确允许的偏好和工作流。

### P9：产品化、可观测性与发布

- OpenTelemetry 覆盖模型、Turn、Tool、Approval、MCP、Sandbox、RPC 和恢复，默认不记录 prompt。
- `hekgemi doctor` 检查配置、凭据、沙箱、Git、MCP、daemon、数据库和线程完整性。
- 使用 Stable、Beta、Experimental 能力成熟度。
- 建立 Windows、WSL、Linux、macOS 测试矩阵和安装包。
- 增加故障注入、长会话、并发、性能、磁盘损坏、网络中断和安全测试。
- App Server 协议带版本和 capability negotiation。

最终发布门槛：官方本地 Codex Stable 能力全部通过或有明确 waiver；100 Turn/24 小时 soak 无损坏和重复副作用；1,000 个 Thread 下可交互；三端协议一致；全量测试全绿。

## 四、测试策略

> **功能优先原则：测试和验证的目的只是保证已经实现的功能能够正常使用，不能本末倒置。HekGemi 会尽量向 Codex 靠齐，但不以严格复刻、穷举式故障注入、长时间 soak 或过度稳定性验证阻塞功能建设。每项功能只补足能够证明其关键路径可用的单元或集成测试；除安全边界和数据损坏风险外，不为追求测试覆盖率延迟后续功能。**

- 契约：Thread/Turn/Item、RPC schema、事件顺序、能力协商。
- 模型：stateless、previous response、Conversation、SSE/WebSocket、incomplete、parallel tools。
- 恢复：在每个持久化边界强杀并重启。
- 安全：沙箱逃逸、symlink、网络、环境变量、审批提升、恶意 MCP/Skill/Hook。
- 客户端：CLI、桌面和 VS Code 对同一事件流产生一致状态。
- 多 Agent：线程限制、权限继承、取消、worktree 冲突和结果汇总。
- Git：dirty tree、无 HEAD、submodule、worktree、未跟踪和二进制文件。
- Live smoke：OpenAI Responses 与兼容端点分别执行多轮、压缩、恢复和工具调用。
- Eval：持续比较成功率、工具错误率、成本、模型调用数、恢复正确性和审批次数。

## 五、实施约束

- **最高优先级是实现用户可用的功能，而不是建设庞大的测试工程。** 测试应与功能风险成比例，只覆盖关键路径、主要失败分支和必要的安全边界。
- “尽量向 Codex 靠齐”指能力和工作流尽量齐全，不要求内部实现、协议细节、界面装饰或稳定性指标逐项严格复刻。
- 24 小时 soak、穷举强杀、全平台完整矩阵、极限性能和大规模故障注入属于发布加固项，不作为 P1–P8 功能开发的前置门槛。
- 当“继续实现新能力”和“继续增加非必要测试”冲突时，默认优先实现新能力；已有功能至少保留一条能够验证其正常工作的自动化路径。
- 核心优先，P1–P3 未通过前不扩展新 UI 或插件市场。
- 新功能只维护一套 Thread/Turn 状态机。
- 优先对齐安全、状态、工具、恢复和工作流，不机械复制装饰性功能。
- OpenAI 官方 Experimental/Under development 能力在 HekGemi 中不得直接标记 Stable。
- 未找到官方依据的核心设计必须在 ADR 中标明 HekGemi-specific 并说明原因。
- 当前 Responses 单轮闭环保留到新 Runtime 完成相同 live smoke 后再删除。
