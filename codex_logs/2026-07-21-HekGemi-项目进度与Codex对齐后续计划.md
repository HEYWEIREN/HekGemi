# HekGemi 当前项目进度、对话工作总结与 Codex 对齐后续计划

> 日期：2026-07-21  
> 项目：`/home/heweiren/work/HekGemi`  
> 测试工作区：`/home/heweiren/work/HekGemi_test`  
> 本文定位：以当前代码、当前 TUI 实测、本对话结论和 OpenAI 官方文档为准，纠正此前“P1–P9 已完成”这类过于宽泛的表述。

## 一、当前总判断

HekGemi 已经不再只是 `mini-swe-agent` 的单轮封装，而是形成了一个覆盖面较广的本地编码 Agent 原型：具备 Thread/Turn 持久状态、Responses 模型循环、工具调用、审批、Sandbox、Textual TUI、Git/Review、子 Agent、扩展系统以及桌面/IDE/后台任务等代码入口。

但“模块和 RPC 已存在”不等于“完整 Codex 产品体验已经完成”。当前最准确的状态是：

- 核心 Agent 闭环已经可用，能够完成读取、分析、审批、修改、测试和多轮继续。
- WSL 下 `workspace-write`/`read-only` 的 Bubblewrap Sandbox 已实测有效。
- Thread、上下文、权限、Git/Review、审批和中断的简单路径已经由用户验证。
- P1–P9 的大部分领域都有实现骨架或可运行路径，但成熟度不一致；后半段不少能力仍停留在 RPC、模块或简化 UI 层。
- 目前距离 Codex 最大的差距不再是“有没有类和接口”，而是上下文管理、模式指令、命令语义、事件展示和多表面一致性。
- TUI 当前是最接近可实际使用的入口，但消息重复、事件漏显、恢复不回填、命令反馈弱等问题会直接破坏产品体验。

项目继续遵循以下原则：

> 功能和工作流优先。测试只用于证明关键功能可用、修复已知回归和保护安全边界，不以长时间 soak、全平台穷举或像素级复刻阻塞功能建设。

## 二、本对话主要完成的工作

### 1. 建立完整 Codex 本地产品对齐路线

- 分析 HekGemi 相对完整 Codex 本地体验的差距。
- 编写 `2026-07-20-HekGemi-完整Codex本地产品对齐计划.md`，规划 P0–P9。
- 将“尽量靠近 Codex，但功能优先，不要为了严格测试本末倒置”写入计划。
- 以自研 Python Runtime、统一 App Server、SQLite/JSONL、TOML 配置和 `HEKGEMI_HOME=~/.hekgemi` 为主要架构方向。

### 2. 建立 P1–P9 功能基线

本轮持续实现或补齐了以下代码域：

- Thread/Turn/Item、ThreadManager、ThreadStore、checkpoint、恢复、分叉、归档、目标和事件流。
- JSON-RPC App Server，以及 stdio、WebSocket、Unix socket 等入口。
- OpenAI Responses 模型路径、SSE、工具调用、usage、reasoning/incomplete 状态和兼容端点 fallback。
- Sandbox、审批、取消、配置、workspace trust、AGENTS.md、Skills、Hooks、Plugins 和 MCP。
- Textual TUI、React/Tauri、VS Code 扩展入口。
- Git、Review、子 Agent、worktree、后台终端、定时任务、浏览器、附件、Memory、doctor、telemetry 和 capability maturity 等基线模块。
- 建立 ADR 和 `docs/architecture/codex-parity.md` 能力矩阵。

上述“建立基线”应理解为功能路径或模块存在，不能继续等同于全部完成和全部验证。

### 3. 处理模型与 Responses 兼容问题

本对话中实际遇到并定位了几个关键问题：

- `openai/gpt-5.5` 被兼容服务当成完整模型名，导致 `model_not_found`；当前端点应使用其实际支持的 `gpt-5.5`。
- TUI 命令路径曾错误调用 Textual `call_from_thread`，导致 `/model` 报“必须从不同线程调用”；随后命令可正常执行。
- Responses 本地历史把只属于响应对象的 `status` 字段重新发送到 `input[]`，导致 `Unknown parameter: input[3].status`；根因属于 Agent 的请求重放/序列化错误，而不是用户输入错误。
- 工具调用恢复过程中曾出现 `No tool output found for function call`，说明 function call 与 function call output 的配对、压缩边界和重启恢复必须继续作为核心约束。

### 4. 建立 TUI 专用测试仓库

在 `/home/heweiren/work/HekGemi_test` 建立了用于真实 Agent 工作流的测试夹具，包括：

- `AGENTS.md`、`README.md`、`TUI_TEST_GUIDE.md`。
- 带有预设缺陷的 `src/hekgemi_fixture/inventory.py`。
- `tests/test_inventory.py` 和 `scripts/run_tests.py`。
- 慢任务、排序脚本、Hook 示例、Skill 示例、Git 仓库和 `.hekgemi/config.toml`。

通过该仓库验证了 Agent 能发现 `inventory_value()` 的数量计算错误、请求修改审批、修改实现并运行测试，最终得到 4 个测试通过。

### 5. 完成 TUI 第一轮真实验证

本对话已经实际证明：

- TUI 能启动并创建 Thread。
- 可以切换模型并向兼容 Responses 端点发起请求。
- 用户消息、Turn 启动/完成和错误能进入事件流。
- Agent 可以读取项目规则和代码、调用工具、请求审批、继续执行、修改文件并运行测试。
- `/approve`、`/reject`、`/model`、`/permissions`、`/plan`/`/work`、`/status`、`/diff`、`/resume`、`/fork`、`/review`、`/stop` 等简单路径已经得到部分或用户确认的验证。
- Thread 中能够继续上一轮任务，而不是每次完全从零开始。

### 6. 完成 WSL Sandbox 实际探针验证

此前的代码修改任务不能证明 Sandbox 安全性，因此本轮使用完全位于临时目录的探针重新验证。

当前环境结果：

```text
read-only      -> bubblewrap, degraded=false, network=false
workspace-write -> bubblewrap, degraded=false, network=false
danger-full-access -> local
```

实际探针结果：

- workspace 内普通写入成功。
- workspace 外宿主路径写入失败，宿主文件未生成。
- `.git` 写入失败，返回只读文件系统。
- workspace 内 symlink 指向外部后写入失败，外部文件未生成。
- 绕开命令关键字检测、直接使用 Python socket 连接公网，返回 `Network is unreachable`。
- `read-only` 下 workspace 内写入失败。

因此，可以确认当前 WSL 的 Agent shell 路径确实在使用 Bubblewrap，而不是 degraded 字符串过滤模式。

仍需保留的实现边界：

- `danger-full-access` 明确没有 OS 文件隔离。
- `.git/.hekgemi/.codex/.agents` 只有在启动命令时已经存在才会重新只读挂载；不存在的保护目录仍可能在单次命令中被创建。
- 需要继续检查所有 Git、插件、MCP、浏览器和其他子进程是否都经过统一 Sandbox，而不是直接 `subprocess`。
- Windows 原生受限令牌/Job Object 尚不能视为与 WSL Bubblewrap 等价完成。

### 7. 审计自动压缩行为

测试工作区人为设置：

```toml
[agent]
max_context_messages = 24
```

当前 Thread `019f8414-62b1-7191-9bc9-ea07076b484e` 的 rollout 中实际存在 9 次 `agent/compacted`，并非界面上容易观察到的 3 次。

当前算法的问题是：

- 使用消息条数而不是 token 数触发。
- 每批工具调用后检查一次，工具调用和输出会迅速增加消息数。
- 触发阈值是 24，但压缩后仍保留最近 24 条，再额外加入 system message 和 summary，因此上下文仍大于 24。
- 为避免截断 function call/output 配对，实际还可能保留 25–26 条。
- 下一批工具完成后又立刻满足阈值，形成连续重复压缩。
- 当前“summary”只是把旧消息拼接后截取最后 12,000 字符，不是语义摘要，会重复吞入旧 summary，并可能丢失目标、决策或未决事项。

这属于真实功能缺陷，应优先修复。

### 8. 审计 `/plan`、权限和 Slash Commands

当前 `/plan` 只是在已有 Agent 实例上把所有非 read 风险工具设为 deny；它没有完整 Plan 指令、没有持久化，也不会进入 checkpoint。新 Thread 在 Agent 尚未创建时执行 `/plan`，还可能得到 `accepted=true, handled=false`。

`/permissions read-only` 则会持久化 Thread 权限并重建 Sandbox。两者有“都能阻止修改”的效果重叠，但职责不同：

- Plan 是工作阶段和模型行为。
- Permissions 是操作系统执行边界。

同时发现多项命令只完成了 RPC 或占位事件，没有完整产品语义，例如 `/copy`、`/raw`、`/personality`、`/feedback`、`/mention`。`/goal` 当前主要是元数据，还没有可靠注入每个 Turn 的模型上下文。

## 三、当前功能进度分层

### A. 已验证可用

- Responses 基础请求和多轮 Agent 工具闭环。
- TUI 启动、输入、审批、修改、测试和最终回答。
- Thread/上下文、权限、Git/Review、审批和中断的简单用户路径。
- WSL Bubblewrap 的 workspace-write、read-only、保护目录、symlink 和断网隔离。
- SQLite/JSONL 中存在可追踪的 Thread、Turn、Item、审批、工具和 compaction 事件。

### B. 已实现，但仍需完成语义或集成

- Thread 恢复、分叉、归档、目标、手动压缩和跨端协议。
- Responses 状态模式、兼容 Provider 和失败回退。
- Plan/Work、审批范围、模型/权限切换。
- Git action、独立 Review Thread、子 Agent、worktree 和后台终端。
- AGENTS.md、Skills、Hooks、Plugins 和 MCP。
- React/Tauri、VS Code、浏览器、自动化、Memory、doctor 和 telemetry。

这些项目不能仅凭类、RPC 或构建成功继续标记为“完整 Codex 体验已完成”，必须以主工作流能否被真实用户使用为准。

### C. 当前明确存在问题

- 自动压缩反复触发，摘要质量不足。
- Plan 模式没有专门指令、不可持久化、首次使用可能无效。
- 权限、Goal、Personality、Review 等影响模型行为的状态没有统一注入器。
- TUI 使用 append-only `RichLog`，没有基于 Item ID 的状态更新和去重。
- 本地先显示一次用户输入，服务端又产生 user item，容易重复。
- TUI 只处理少量 `item/created`、`turn/*` 和 approval 事件，大量 delta、tool lifecycle、compaction、review/agent activity 没有合适展示。
- `/resume` 只切换 Thread ID，不重建旧 transcript。
- 错误、工具结果和流式 assistant message 的展示层次混乱。
- 多个命令与 Codex 官方语义不一致：例如 HekGemi `/ps` 当前等同于子 Agent 列表，而官方 Codex `/ps` 用于后台终端；HekGemi `/stop` 当前主要中断 Turn，而官方命令主要停止后台终端。
- `/help` 没有列出所有已接受的命令。
- TUI 当前使用进程内 `LocalRpcClient` 直接调用 AppServer，不是真正独立 daemon 客户端；这会限制多客户端同时接入和 daemon 重启恢复体验。
- `docs/architecture/codex-parity.md` 和旧实施状态文档对部分功能使用了过宽的 `Functional` 标记，应改为 Verified / Partial / Skeleton / Not implemented。

## 四、压缩策略决策

### 1. OpenAI 官方信息

OpenAI 官方当前提供两类相关语义：

- Codex `/compact` 的用户体验定义是“总结当前可见对话以释放上下文空间”。Codex 配置同时暴露 `model_auto_compact_token_limit`、`compact_prompt` 和 `experimental_compact_prompt_file`。
- Responses API 支持服务端 `context_management.compact_threshold` 和独立 `/responses/compact`。其返回结果是不可读的机器状态，官方要求原样传入下一次 Responses 请求，不应把它当作人类可读摘要修改。

参考：

- [OpenAI Responses API Compaction](https://developers.openai.com/api/docs/guides/compaction)
- [OpenAI API deployment checklist：Leverage compaction](https://developers.openai.com/api/docs/guides/deployment-checklist#leverage-compaction)
- [Codex CLI Slash Commands](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- [Codex configuration sample](https://learn.chatgpt.com/docs/config-file/config-sample)

### 2. HekGemi 采用 summary-first 的混合策略

根据项目的本地优先、跨 Provider 和可恢复目标，HekGemi 仍以“可读语义 summary”作为主路径：

1. 使用 token 估算或 Provider usage，而不是消息条数触发。
2. 设置高低水位，例如达到上下文 75% 时触发，压缩到约 40%–50%，避免下一轮立即再次压缩。
3. 使用专用 compact prompt 调用模型生成结构化摘要；当前字符串拼接只保留为模型不可用时的降级方案。
4. 摘要至少保留：
   - 用户目标和当前阶段；
   - system/AGENTS/Skill 中仍有效的约束；
   - 已确认的事实、决定和假设；
   - 已修改文件、关键实现和 Git 状态；
   - 已执行命令、测试结果和失败原因；
   - 权限、审批、Sandbox 和环境信息；
   - 未解决问题、待办和下一步；
   - 仍被后续引用的工具结果。
5. system、当前 WorldState、未结束 Turn、pending approval、function call/output group 绝不能拆分。
6. 原始 rollout 保持不可变；摘要只替换模型下一轮使用的上下文窗口。
7. `/compact [参数]` 的参数应作为“摘要关注点”，而不是直接被当成完整 summary。
8. 在 UI 中生成可读 compaction item，显示压缩前后 token、保留区间和摘要内容。

对于真正支持 `/responses/compact` 的原生 OpenAI Provider，可以额外保存官方返回的 opaque compaction item 作为请求优化；该 item 必须原样传递。HekGemi 的可读 summary 仍作为跨 Provider 恢复、UI 展示和 Provider fallback 的规范状态。两者不能互相覆盖或伪装成同一种数据。

## 五、命令与模型指令体系重构

“很多命令没有提示词”需要拆成两类处理。

### 1. 必须影响模型指令的命令

以下命令不能只写一个字段或客户端事件，必须进入下一 Turn 的 WorldState/Instructions：

- `/plan`、`/work`：改变工作阶段、可用工具和回答目标。
- `/goal`：让模型持续知道任务目标、暂停/恢复状态和完成条件。
- `/permissions`：除真正 Sandbox 外，还要告诉模型当前只能读、可以写 workspace，或已获得 full access，减少无意义的失败尝试。
- `/personality`：注入受控的表达风格指令。
- `/review`：使用明确、独立的 reviewer instructions 和结构化输出契约。
- `/mention`、IDE context：把选中文件或上下文作为明确的 input item。

### 2. 不需要模型提示词的客户端命令

以下命令应由 TUI/App Server 完成，不应浪费模型上下文：

- `/copy`：复制最后一条完整 assistant/plan item。
- `/raw`：切换渲染模式。
- `/status`、`/usage`：查询状态。
- `/resume`、`/fork`、`/rename`、`/archive`、`/new`：Thread 生命周期。
- `/ps`、`/stop`：后台终端管理。
- `/plugins`、`/mcp`、`/skills`：浏览和管理能力。

### 3. 建立统一 CommandSpec

所有命令应注册在一处，而不是散落在 TUI `if/elif` 中。每条 CommandSpec 至少声明：

- 名称、别名和参数 schema。
- 是否只能在 idle/running/pending approval 状态使用。
- 是客户端动作、RPC 状态变更，还是需要产生模型 instruction delta。
- 是否持久化到 Thread/Turn。
- 是否需要确认。
- 成功反馈、失败反馈和 TUI 展示方式。
- 所属 maturity：Stable/Beta/Experimental/Placeholder。

`/help`、命令面板、RPC schema 和测试应从同一注册表生成，避免实现和帮助文本分叉。

### 4. Plan Mode 最低完整语义

官方 Codex 将 Plan mode 描述为：收集上下文、提出澄清问题、形成计划，然后再进入实现。HekGemi 至少需要：

- 持久化 `thread.mode = plan|work`。
- 在每个 Turn 重建时注入专门的 Plan instructions。
- Plan 中允许读取、搜索、查看 Git、必要时向用户提问；默认禁止修改和执行有副作用的工具。
- Plan 输出使用可识别的 plan item，而不是普通 assistant 文本。
- `/plan 可选提示` 应把提示作为首次规划请求。
- `/work` 只退出 Plan，不自动提高 Sandbox 权限。
- `/model`、`/permissions`、恢复和 daemon 重启不能丢失 mode。

参考：[Codex best practices：Plan first](https://learn.chatgpt.com/docs/best-practices) 和 [Codex `/plan`](https://learn.chatgpt.com/docs/developer-commands?surface=cli#switch-to-plan-mode-with-plan)。

## 六、TUI 消息与界面管理重构

当前 TUI 最需要的不是增加装饰，而是建立正确的客户端状态模型。

### 1. 建立 Canonical Transcript Store

TUI 不再直接把每个通知 append 到 `RichLog`，而应维护：

```text
ThreadViewState
  turns[]
    itemsById{}
    itemOrder[]
    activeItemIds{}
  pendingApproval
  backgroundTerminals{}
  childAgents{}
  usage
  connectionState
```

所有客户端使用同一套 event reducer；TUI、React/Tauri 和 VS Code 只负责渲染。

### 2. 事件更新规则

- 按 event ID 去重，按线程内 seq 排序。
- `item/started` 创建占位卡片。
- `item/*/delta` 更新同一个 item，不创建重复行。
- `item/completed` 封口并补充 usage/状态。
- tool started/output/completed 在同一工具卡片内更新。
- approval requested/resolved 更新同一审批卡片。
- turn status 只保留一个当前状态，不把每次状态都混入正文。
- 本地发送用户消息后等待服务端 canonical item；不能本地 echo 一次、服务端再显示一次。
- `thread/read/resume` 必须先恢复历史 items，再订阅新事件。
- 普通模式隐藏内部 checkpoint/model_response；`/raw` 才显示完整协议事件。

### 3. 最低可用界面

- Assistant 流式文本正常合并，不重复。
- reasoning summary、tool call、command output、file change、approval、review finding 和 error 有独立样式。
- `/resume` 后能看到原历史。
- `/diff` 使用可滚动 diff 视图，而不是整段 JSON。
- `/status` 显示模型、模式、Sandbox 后端/是否 degraded、审批策略、cwd、Git 分支、token/上下文容量。
- `/agent` 展示子 Thread，可切换、steer、interrupt、close。
- `/ps` 展示后台终端，而不是继续复用子 Agent 列表。
- 命令 palette 根据当前状态禁用不可用命令，并提供参数提示。

## 七、后续工作优先级

### Priority 0：修复核心体验

1. 重写自动压缩为 token 高低水位 + 模型 summary，并消除重复压缩。
2. 建立统一 WorldState/InstructionBuilder，把 mode、goal、permissions、AGENTS、Skills、IDE context 和 reviewer instructions 注入每个 Turn。
3. 持久化 Plan/Work，修复新 Thread `/plan handled=false`。
4. 建立统一 CommandSpec，删除“接受但不处理”的假命令状态。
5. 建立 canonical transcript reducer，修复 TUI 重复、漏显、恢复不回填和流式更新问题。
6. 在 `/status` 中显示真实 Sandbox backend、degraded、network 和 writable roots。

完成标准：用户可以在一个 TUI 中自然完成“计划—读取—修改—审批—测试—Review—压缩—退出—恢复”，界面不重复、不丢关键消息。

### Priority 1：补齐 Codex 主工作流语义

1. 让 `/goal` 真正进入上下文，支持 view/edit/pause/resume/clear。
2. 对齐 `/ps`、`/stop`、`/agent`、`/approve` 的明确职责，避免同名不同义。
3. 完成 `/copy`、`/raw`、`/mention`、`/personality`；不实现前明确标记 unavailable。
4. Review 在 TUI 中展示结构化 findings，并支持定位文件和行号。
5. 子 Agent 面板支持 spawn、wait、steer、interrupt、close 和 Thread 切换。
6. 后台终端在 TUI 中支持持续输出、stdin、resize 和 terminate。
7. `/diff` 包含未跟踪文件并提供结构化文件导航。

### Priority 2：统一 daemon 和多客户端

1. TUI 从进程内 `LocalRpcClient` 迁移为真正 App Server transport 客户端。
2. daemon 负责唯一的 Agent/Thread 状态，TUI、React/Tauri 和 VS Code 均只维护 view state。
3. 完成 initialize/capability negotiation、断线重连、事件补放和 event ID 去重。
4. 验证同一 Thread 能在 TUI、桌面和 VS Code 之间切换，不丢消息、审批和 active Turn。
5. 明确 Desktop/IDE 当前哪些是完整交互、哪些只是构建骨架，并更新 parity 矩阵。

参考：[Codex App Server](https://learn.chatgpt.com/docs/app-server)。

### Priority 3：扩展与高级能力产品化

1. Skills：命令面板浏览、完整读取、触发提示和执行状态。
2. Plugins：安装/卸载/启用/禁用、来源和残留进程管理。
3. MCP：状态、tools/resources/prompts 浏览、OAuth/elicitation UI 和崩溃恢复。
4. 浏览器：安装检测、操作时间线、截图展示和敏感动作确认。
5. 自动化：计划列表、下一次运行、失败/审批状态和重启恢复。
6. Attachments、图片、Computer Use 和 Memory 的真实端到端交互。

### Priority 4：必要安全补洞与发布整理

1. 保护目录即使原本不存在也不能在 workspace-write 中被创建或修改。
2. 所有 shell、Git、后台终端、Hook、Skill、Plugin、MCP 和浏览器子进程统一经过 Sandbox/Policy Gateway。
3. `danger-full-access` 使用真正二次确认，不由 TUI 根据参数自动填 `confirmed=true`。
4. 完成 Windows 原生 Sandbox；macOS Seatbelt 至少做一次真实功能验证。
5. 修正旧状态文档和 parity 矩阵，避免把 Skeleton 写成 Functional。
6. 整理当前大量未提交文件，按核心 Runtime、TUI、客户端和扩展拆成可审查提交。

## 八、最低必要验证策略

后续每项功能只做与风险相称的验证：

- 压缩：构造一次超过 token 高水位的对话，确认只压缩一次、摘要保留目标/改动/测试/待办，并能继续完成下一 Turn。
- Plan/指令：确认 `/plan` 跨 Turn/重启存在，禁止写；`/work` 恢复工作模式但不改变 Sandbox。
- TUI reducer：用一段固定事件流验证不重复、delta 合并、tool/approval 状态更新和 resume 回填。
- CommandSpec：每个已公开命令至少一条成功路径；未实现命令不出现在 Stable 菜单。
- Sandbox：保留当前 workspace escape、保护目录、symlink、read-only 和 raw socket 五个探针作为安全回归。
- 跨端：同一 Thread 在两个客户端之间轮流完成两个 Turn 即可证明基本一致性。

不把 24 小时 soak、1,000 Thread 压测、全平台穷举和视觉像素对齐作为当前功能阶段的前置条件。

## 九、建议立即执行的实现顺序

```text
1. Compaction v2
2. WorldState / InstructionBuilder
3. Plan/Work 持久语义
4. CommandSpec 注册表
5. Canonical transcript reducer
6. TUI 消息卡片和 resume 回填
7. /goal、/ps、/agent、/review 等主工作流补齐
8. 独立 daemon 与多客户端重连
9. MCP/Plugins/Browser/Automation 产品化
10. 安全补洞、文档校正和提交整理
```

这一路径优先解决目前真实使用中最明显的问题，不会继续用增加模块数量掩盖核心上下文和 TUI 体验缺陷。

## 十、文档状态说明

- `2026-07-20-HekGemi-完整Codex本地产品对齐计划.md`：保留为目标蓝图。
- `2026-07-20-HekGemi-Codex对齐实施状态.md`：属于早期宽口径状态快照，其中“P1–P9 已完成”和“WSL 未安装 bubblewrap”等内容已不再准确。
- 本文：作为 2026-07-21 起判断当前真实进度和安排后续工作的首要说明。

