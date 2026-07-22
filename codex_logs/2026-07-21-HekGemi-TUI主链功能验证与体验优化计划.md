# HekGemi TUI 主链功能验证与体验优化计划

## 总结

本轮聚焦 TUI 的真实可用闭环，同时保证 CLI/Web 继续使用一致的 Thread、Turn、Item、命令和事件语义。暂不扩展为完整 Priority 0–1，也不进行独立 daemon、Compaction v2 或完整 Plan Mode 重构。

实现参考 `openai-python 2.46.0` 源码的判别联合类型、事件生命周期、错误边界和 opaque item round-trip 设计，以及 Responses 流式事件、Function Calling 和 OpenAI Cookbook 的 Codex/compaction 指南。以上仅作为实现参考，不要求 HekGemi 改为 SDK 驱动或照搬 SDK 代码。

## 实施变更

### 1. 建立可信测试基线

- 验证 Response 序列化失败时保留原始 `FormatError`。
- 验证默认 cost tracking 对零成本、缺失成本和计算异常的既有失败契约；区分业务回归与用户级环境变量覆盖。
- 在 editable install 环境验证 CLI 入口，不为环境缺失修改业务代码或放宽断言。
- 将测试分为快速主链门禁、外部依赖测试和 live smoke；不以 benchmark、live API 或全平台测试阻塞本轮交付。

### 2. 建立 canonical 客户端状态与事件 reducer

- 新增无 Textual 依赖的 `ThreadViewState`，保存 turns、按 ID 索引的 items、显示顺序、pending approval、usage、thread status、后台终端、子 Agent、连接状态、最后 seq 和已处理 event ID。
- reducer 按 event ID 去重、按 seq 应用事件，支持乱序补放、重复通知和 resume 后继续订阅。
- 保留兼容的原子 `item/created`，新增 `item/started`、`item/delta`、`item/completed` 流式生命周期；所有事件使用稳定 `itemId`，tool 使用稳定 `callId`。
- Python 与 TypeScript 共同消费一套 JSON 事件夹具，保证 TUI 与 Web reducer 得到一致的最终状态。

### 3. 补齐 Runtime/App Server 事件语义

- 将 Responses typed stream event 转换为 HekGemi canonical events；provider 原始事件只作为 raw diagnostics 保存。
- assistant text、reasoning、function call arguments、tool execution/output 和 error 更新对应的同一 item。
- 保持 reasoning、function call 与 output 配对；非流式 Response 归一化为同一 item 结构。
- 明确最终 assistant item 的唯一生产者，非 Agent executor 保留 fallback final item。
- `thread/resume` 在旧字段之外增加 `events`、`cursor`、`pendingApprovals` 和累计 usage。
- 客户端恢复时先订阅并缓存实时通知，再按 snapshot cursor 合并，消除快照与订阅间的事件缺口。

### 4. 重构 TUI transcript 与交互

- 使用可按 item ID 更新的滚动容器和 item widgets 替代正文 `RichLog`；普通模式隐藏 checkpoint/model response，`/raw` 展示诊断事件。
- 用户提交后等待服务端 canonical user item，不在客户端本地 echo。
- 为 user、assistant、reasoning、tool、command output、file change、approval、review finding、compaction 和 error 提供可区分的卡片。
- assistant delta、tool 生命周期和 approval 生命周期原位更新。
- `/resume`、`/new`、`/fork` 清理旧 view state、恢复目标历史并重新绑定事件。
- `/status` 展示 thread、model、mode/maturity、permission、sandbox backend/degraded/network/writable roots、cwd、Git 分支和 token usage。
- `/diff` 使用可滚动面板并包含未跟踪文件；review finding 显示 priority、文件和行号。
- 审批提供按钮和命令入口；`danger-full-access` 必须二次确认。
- 可能阻塞的 RPC/命令在线程 worker 中执行，UI 更新回到 UI 线程。

### 5. 统一 Slash Command 注册与语义

- 建立单一 `CommandSpec` 注册表，声明名称、别名、参数、允许状态、handler、maturity、确认要求和帮助文本。
- `/help`、TUI 命令提示和 App Server command metadata 均来自该注册表；禁止 `accepted=true, handled=false`。
- `/interrupt` 中断当前 Turn，并保留 `/stop-turn`；`/ps` 查看后台终端，`/stop <terminal-id>` 停止终端；`/agent` 专用于子 Agent。
- `/plan`、`/work`、`/compact` 标为 Experimental，未实现命令标为 unavailable。
- `/raw`、`/status`、`/help` 等纯客户端命令不进入模型上下文。

### 6. 保持 CLI/Web 自洽

- CLI `exec/resume/thread-show` 复用 canonical Runtime，JSON 输出保持统一的 thread/turn/status/usage/error 字段。
- Web REST/SSE 转发 canonical events，不维护独立的 message/status/done 业务语义。
- Web snapshot 使用与 `thread/resume` 相同的历史和 cursor，TypeScript reducer 使用共享事件夹具验证。
- 保留进程内 `LocalRpcClient`，但 reducer、hydration 和 command dispatch 不依赖传输实现。

## 公共接口变更

- Event envelope 保持 `{id, thread_id, turn_id, seq, type, timestamp, data}`。
- Canonical item 至少包含 `{id, type, status}`，按类型附加 `content`、`summary`、`callId`、`name`、`output`、`isError` 和 `metadata`。
- 新增 `item/started`、`item/delta`、`item/completed`，保留 `item/created`。
- `thread/resume` 增量增加 `events`、`cursor`、`pendingApprovals`、`usage`，不删除原字段。
- 新增命令元数据查询接口；未实现或状态不允许的命令返回明确错误。
- 原始 OpenAI/provider stream event 不作为跨客户端公共协议。

## 测试与验收

- reducer 夹具覆盖重复/乱序、三段 assistant delta、reasoning、tool 生命周期、审批、错误、turn 完成、raw 过滤和 resume 补放。
- Textual 覆盖历史恢复、用户消息不重复、单卡流式更新、tool/approval 原位更新、线程切换、状态详情、diff 面板和 full-access 二次确认。
- App Server 覆盖生命周期、resume cursor、相同通知、命令错误和未跟踪文件 diff。
- Web 使用同一事件夹具，并执行前端测试和 TypeScript 构建；CLI 在 editable install 环境验证入口和契约。
- live provider smoke 和完整人工交互验收需要有效模型凭据，单独执行，不把未运行项标为 Verified。

## 范围边界

- 本轮不实现 Compaction v2、统一 WorldState、完整 Plan/Work 持久化、独立 daemon、MCP/Plugin/Browser 产品化或像素级 Codex 复刻。
- 现有未提交改动均视为用户工作，仅修改与本计划直接相关的文件。
- 仅把自动化实际通过的能力记录为 automated verified；live provider 人工验收保持 pending。

## 本轮验证记录（2026-07-21）

- `MSWEA_COST_TRACKING=default` 下 Python 主门禁：455 passed，10 skipped。
- Runtime/Codex/Web 定向门禁：66 passed。
- TUI/reducer 定向验收：8 passed。
- Web 前端：7 passed；TypeScript/Vite build 通过。
- VS Code extension TypeScript build 通过。
- Ruff（本轮 Python 变更）通过。
- editable install 后 `hekgemi --help`、`mini --help` 和 CLI integration 均通过。
- 用户级 `.env` 中 `MSWEA_COST_TRACKING=ignore_errors` 是此前四项 cost 契约失败的原因，不修改业务代码；Response `FormatError` 被序列化异常遮蔽的真实回归已修复。
- live provider TUI 人工 smoke 未执行，状态保持 pending。
