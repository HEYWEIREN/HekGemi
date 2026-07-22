# HekGemi Goal 完成总结与 Codex CLI 差距清单

> 日期：2026-07-22  
> 项目：`/home/heweiren/work/HekGemi`  
> Goal：在不横向扩张产品范围的前提下，使本地 Agent 的运行语义和 TUI 逐步逼近 `openai/codex` CLI。  
> 当前结论：**Goal 仍在进行中。底层 Turn、完成、工具、上下文语义已基本切换到 Codex 式主线；距离“近似 Codex CLI 的完整 TUI”主要还差真实长连接进程、实模端到端验收、沙箱覆盖闭环和 TUI 深层交互。**

## 1. 判断口径

本文不把“代码里存在一条功能路径”等同于“已经与 Codex CLI 对齐”。状态分为：

- **完成**：核心语义已实现，并有直接自动化测试覆盖。
- **基线完成**：主路径已经可用，但仍缺真实模型、进程重启、长会话或人工 TUI 验收。
- **未完成**：仍会影响 Codex CLI 式运行语义或实际使用体验。

本文以当前源码和测试为准，替代较早日志中已经过时的判断。例如，旧文档提到的“必须调用工具才能结束”“`submit` 重复完成”“compaction 只做消息裁剪”“TUI 只追加 RichLog”“TUI 仍在进程内调用 manager”等问题，当前均已有实质性修正。

## 2. 原 Goal 八项优先工作的完成情况

| 优先项 | 状态 | 当前结果 | 尚存边界 |
|---|---|---|---|
| 移除“每次响应必须调用工具”的硬约束 | **完成** | 原生 `agentMessage` 可以直接结束 Turn；没有工具调用时不再被协议层错误拒绝。 | 仍需真实 OpenAI Responses 长会话 smoke test。 |
| 取消 `submit` 作为正常完成机制 | **完成** | assistant 最终消息成为唯一正常完成内容；兼容旧 `submit` 数据时不会再生成重复提交卡片和 assistant 消息。 | 仅保留旧会话兼容路径，不应重新成为新 Turn 的主协议。 |
| 建立唯一权威 Core 状态机 | **完成** | Core 负责 Thread、Turn、Item 生命周期；每个 Core 事件有唯一生产者；executor 不能伪造 Core-owned 事件；同一 Thread 只允许一个活动 Turn。 | 还需用独立 App Server 重启、多个客户端重连继续验证跨进程一致性。 |
| 实现真正的 Codex `apply_patch` 方言 | **完成** | 已支持 `*** Add File`、`*** Update File`、`*** Move to`、`*** Delete File`、上下文定位和 EOF；拒绝普通 unified diff 与越界路径。 | 后续重点是 UI 中的 patch/diff 展示与审批体验，不是继续扩充另一套 patch 语法。 |
| token-aware、模型驱动、持久化 compaction | **完成（核心）** | 自动压缩按 token 估算触发，摘要由模型生成；compaction 作为结构化 Item/Event 持久化；保留系统消息和完整工具调用/输出边界；支持手动与自动压缩。 | 尚需实模长会话验证摘要质量、失败恢复和多次压缩后的上下文稳定性；尚未复刻 Codex 的远端 opaque compact 路径。 |
| 区分请求、协议、工具、审批指标 | **完成** | 已分别记录模型请求开始/成功/失败、协议接受/拒绝、工具开始/成功/失败、审批请求/同意/拒绝。 | 后续只需补充长期统计展示与诊断，不应再混回单一“失败次数”。 |
| App Server 真实进程边界与版本化协议类型 | **基线完成** | TUI 通过 stdio 启动独立 App Server 子进程；使用 JSON-RPC；协议清单和 Python/TypeScript 类型由生成器维护；审批走连接级 server request。 | 当前仍是“TUI 启动并持有一个子进程”，不是可独立存活、供多个客户端重连的长期 daemon。部分官方 Turn 参数仍明确拒绝。 |
| 深化 TUI active cell、聚合、折叠和状态 | **基线完成** | 已有 ID-keyed canonical transcript、active cell、同卡流式更新、连续工具聚合、重复读取合并、失败模型尝试折叠、长工具输出折叠、恢复去重、状态详情、diff 与审批弹窗。 | 仍缺 Codex CLI 级 item 专属 cell、稳定的长会话/重连体验、后台任务与子 Agent 状态呈现，以及系统性的人工终端验收。 |

## 3. 已完成的配套语义

这些工作不是横向增加产品功能，而是为了让同一套 Codex 式 Turn 状态机能够闭环：

### 3.1 Turn 控制

- `turn/interrupt` 使用精确的 `{threadId, turnId}`，并以空对象返回成功。
- `turn/steer` 支持 `expectedTurnId`，会拒绝过期 Turn、空输入、Review Turn 和 Compact Turn。
- steer 内容以 `AdditionalContext` 进入下一个模型边界，不会被 TUI 私自拼成另一套会话语义。
- Turn 类型已持久化区分 `regular`、`review`、`compact`。

### 3.2 Turn 上下文

- `turn/start` 已接入 cwd、model、权限、审批策略、沙箱、网络、reasoning effort/summary、service tier、personality、collaboration mode、developer instructions 和 additional context。
- sticky 配置变化会重建 executor；每个 Turn 保存不可变上下文快照。
- `AdditionalContext` 已区分 application/developer 与 untrusted/user 输入，并在跨 Turn 和恢复时去重。
- `clientUserMessageId` 会持久化并在恢复后的 `userMessage` 上保留。
- Responses metadata 通过 `x-codex-turn-metadata` 传递，并拒绝覆盖 Core 保留身份字段。
- `outputSchema` 只影响当前 Turn，并映射到 Responses `text.format`。

### 3.3 Review、审批与恢复

- `review/start` 默认创建当前 Thread 内的 Review Turn，也支持 detached child review。
- Review Agent 使用只读权限，并产出结构化 finding。
- 审批请求由 App Server 发给当前连接；拒绝、取消和执行结果均进入持久化事件流。
- TUI resume 从 canonical transcript 恢复，并对缓存通知去重；未完成工具不会在重启后被静默重放。

### 3.4 Responses 与输入

- 已具备原生 Responses HTTP/SSE 主路径，以及 stateless、`previous_response_id`、conversation fallback 和 encrypted reasoning 状态模式。
- 支持并行工具调用、结构化输出 schema、Turn metadata、图片/文件结构化输入和输入历史。

## 4. 当前验证证据

最近一轮与本 Goal 直接相关的自动化验收结果：

```text
tests/codex + tests/runtime：128 passed
TUI 定向测试：8 passed
协议类型生成器 --check：passed
相关 Python Ruff：passed
frontend npm run build：passed
```

核心测试覆盖包括：

- 无工具原生完成、并行工具、SSE、Responses 状态模式和旧 `submit` 修复。
- `apply_patch` 增删改移、上下文/EOF 和路径安全。
- 自动/手动 compaction、模型摘要、持久化恢复和工具调用边界。
- 100 Turn 与多次重启、fork 边界、未完成工具中断且不重放。
- Core 事件生产权、App Server 合同、审批 server request、interrupt/steer/review。
- active cell、工具聚合、读取合并、失败折叠、resume 去重、状态和 diff。

这些结果证明当前主语义具备确定性回归保护，但**不能替代真实模型、真实终端、长时间运行和进程故障场景的验收**。项目中的宽口径 parity matrix 只能表示“功能路径存在”，不能作为 Goal 完成证明。

## 5. 距离逼近 Codex CLI 还差什么

### P0：先闭合运行语义和真实使用链路

#### 5.1 把 App Server 从“子进程边界”升级为“长期权威进程”

当前 TUI 的 `StdioRpcClient` 会为自己启动并持有一个 App Server 子进程。这已经消除了 UI 直接调用 manager 的进程内耦合，但还没有达到 Codex App Server 的完整产品形态。

需要完成：

- App Server 可独立启动并长期持有 Thread/Turn 执行状态。
- TUI 退出或崩溃后，活动 Turn 不因客户端生命周期被错误终止。
- 新客户端可按 cursor 重连，恢复同一 canonical transcript 和未完成审批。
- 多客户端订阅时仍只有 Core 生产事件，客户端只做投影。
- 明确 stdio、Unix socket、WebSocket 的生命周期、鉴权和断线语义；TUI 默认路径至少先在 WSL 上闭环。

#### 5.2 做一次真实模型驱动的 TUI 主链验收

自动化测试已经覆盖协议，但尚缺一条能够证明产品真的“像 Codex CLI 工作”的实模链路：

```text
new/resume
  -> 普通 agentMessage 直接完成
  -> read/search
  -> apply_patch
  -> 审批同意与拒绝
  -> test command
  -> steer + interrupt
  -> review
  -> manual/auto compact
  -> 退出 TUI
  -> 重连并继续
```

验收时必须确认：没有重复 user/assistant 卡片，没有漏失 Item，没有工具副作用重放，active cell 始终唯一，审批和失败状态在恢复后仍准确。

#### 5.3 补齐沙箱与审批的执行覆盖

沙箱策略已经存在，但要逼近 Codex CLI，不能只验证 shell 主工具：

- Git、包管理器、Hooks、Skills、MCP、后台终端和子 Agent 产生的子进程都必须经过同一执行/审批边界。
- 在目标平台 WSL 上增加真实越界写、网络访问、进程树取消和拒绝后的无副作用测试。
- 明确 degraded sandbox 的可见状态，不能让“未安装 bwrap”看起来像完整隔离。
- 再决定是否支持 Codex 的 exec policy amendment、network approval amendment 等更细策略。

### P1：补齐协议和上下文保真度

#### 5.4 收敛仍被拒绝的官方 Turn 参数

当前本地 runtime 明确不支持或只支持子集：

- `externalSandbox`
- 额外 `sandboxPolicy.writableRoots`
- 额外 `runtimeWorkspaceRoots`
- 非 `user` 的 `approvalsReviewer`
- `environments`
- `multiAgentMode`

这些不应一次性全部实现。应先按 Codex CLI 本地核心场景排序：多 workspace root 与审批/沙箱语义优先；环境集成和多 Agent 模式保持显式 capability 缺失，避免“协议接受但运行时忽略”。

#### 5.5 提升协议类型的完整性

现有版本化 manifest 和生成类型已经建立，但部分 Item、notification 和实验字段仍使用宽泛 JSON 对象。

需要完成：

- 为稳定的 Thread/Turn/Item、审批、review、compaction 和错误结构生成强类型。
- 建立与选定 `openai/codex` 版本的协议 diff 检查，升级时明确 added/changed/unsupported。
- 服务端返回 capability 时必须与真正可执行能力一致。
- 保持“Core event -> wire notification”单向映射，禁止 TUI 重新发明生命周期。

#### 5.6 强化 Responses 与 compaction 的生产级行为

- 做真实 SSE 中断、限流、网络断开、服务端错误和重试边界测试。
- 验证 `previous_response_id`、conversation 和 stateless 在 resume/compact 后不会串状态。
- 长会话连续多次 compaction，检查目标、已改文件、失败尝试和未完成工作不会被摘要丢失。
- 评估是否接入官方远端 `/responses/compact` opaque item；在此之前保留当前模型摘要实现，并明确 capability 差异。

### P2：在语义稳定后深化 TUI

#### 5.7 从通用卡片走向 Codex 式 Item cell

- 为 command、file change、reasoning、review finding、approval、compaction 分别提供稳定 cell。
- file change cell 展示文件级摘要、patch/diff、审批和执行结果，而不是退化成通用工具文本。
- command cell 展示运行中、耗时、退出码、聚合输出和失败折叠。
- active cell 只承载当前活动 Item；完成后冻结为历史 cell，恢复时不重新播放动画或重复追加。

#### 5.8 补足长任务状态，而不是先堆 slash command

- 底部状态应稳定显示当前 Thread/Turn、模型、权限/沙箱、上下文使用量、运行时间和连接状态。
- 后台终端、子 Agent、审批等待和 compaction 应有可见但克制的状态入口。
- 改善长输出滚动、历史 cell 折叠、输入焦点、窄终端布局和终端 resize。
- 建立关键 transcript 的 snapshot/golden 测试，再做视觉细化。

## 6. 当前不应优先做的事项

以下内容不是完全不做，而是不应抢占上述 P0/P1：

- 像素级复刻 Codex 配色、边框和动画。
- 继续增加大量 slash command。
- 扩展与 CLI 主链无关的 Web、桌面、浏览器自动化或 marketplace 能力。
- 为未来可能使用的场景提前设计复杂抽象。

判断标准始终是：**这项工作是否让本地 TUI 更忠实地呈现同一个 Codex 式 Core Turn，而不是让 TUI 替另一套 Agent 语义做补丁。**

## 7. Goal 的结束标志

只有同时满足以下条件，才可将“近似 Codex CLI 的 TUI”标记为完成：

1. 原生 assistant 消息、工具调用、审批、失败、interrupt、steer、review、compact 都由同一 Core 状态机驱动，无重复或竞争生产者。
2. App Server 是真实、可重连的权威进程；TUI 重启不会破坏正在执行或已持久化的 Turn。
3. 至少一条真实 OpenAI Responses 主链完整通过，并覆盖 SSE、工具、审批、结构化输出、metadata 和 compaction。
4. WSL 的 workspace-write/read-only/网络策略有真实逃逸测试，所有主要子进程入口纳入同一边界。
5. 100+ Turn、连续 compaction、App Server 重启、TUI 重连后 transcript 与副作用仍保持一致。
6. TUI 对主要 Codex Item 有专属 cell，active cell、工具聚合、失败折叠、diff、审批和状态展示在真实终端中通过人工验收。
7. 与选定 `openai/codex` 版本的协议差异有机器可检查清单；未支持字段会明确拒绝或声明 capability，绝不静默忽略。

## 8. 建议的下一实施切片

下一阶段只做两件相互验证的事：

1. **长期 App Server + cursor 重连**：先定义进程生命周期和断线不丢 Turn 的验收测试，再把 TUI 从“拥有子进程”改为“连接权威进程”。
2. **真实 Responses TUI 验收脚本**：跑通 `agentMessage -> apply_patch -> approval -> test -> steer/interrupt -> compact -> resume`，把发现的问题修在 Core/协议层，不在 TUI 增加特殊补丁。

完成这两个切片后，再进入 Item 专属 cell 与长任务状态展示；这条顺序最贴近当前 Goal，也最能缩小与 Codex CLI 的真实差距。

## 9. 主要证据位置

- Core Agent 与 compaction：`src/minisweagent/agents/codex.py`
- Thread/Turn 状态与上下文：`src/minisweagent/runtime/manager.py`、`store.py`、`types.py`
- Core 到 Codex wire 映射：`src/minisweagent/runtime/wire.py`
- App Server 与协议：`src/minisweagent/app_server.py`、`src/minisweagent/protocol/`、`scripts/generate_protocol_types.py`
- TUI 与 stdio 客户端：`src/minisweagent/tui.py`
- 关键回归：`tests/codex/`、`tests/runtime/`
- 官方对照：[`openai/codex`](https://github.com/openai/codex)，重点参考 `codex-rs/core`、`codex-rs/app-server`、`codex-rs/app-server-protocol` 与 `codex-rs/tui`。

