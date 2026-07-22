# HekGemi 距离完整 Codex 的差距与路线图

> 日期：2026-07-22  
> 项目：`/home/heweiren/work/HekGemi`  
> 目标：说明 HekGemi 距离“完整、可靠、可长期使用的 Codex”还缺哪些能力，并给出可验收的优先级。  
> 口径：以当前源码、自动化测试、人工 TUI 反馈和 2026-07-22 获取的 OpenAI 官方 Codex 文档为依据。

## 1. 结论

HekGemi 当前已经是一个**核心 Agent 语义较完整、TUI 主链可运行的本地 Codex 原型**，不是只有聊天框的 Demo：

- 已有 Thread、Turn、Item、Store、Resume、Fork、Review、Compaction 和审批主线。
- 已有原生 Responses HTTP/SSE、工具调用、结构化输入、图片输入和持久化事件。
- 已有独立 stdio App Server 子进程、版本化协议类型和多个客户端框架。
- TUI 已有历史 Thread 选择器、专属 Cell、active cell、状态栏、diff、审批、steer 和 interrupt。
- 最近已经修复 Assistant 重复投影和 Fork 后 checkpoint markup 解析错误。

但它距离“完美 Codex”的主要差距已经从**功能存在性**转移到下面四层：

1. **可靠性**：长期 App Server、断线重连、崩溃恢复、Exactly-once 副作用和真实长会话。
2. **安全性**：所有执行入口统一进入沙箱、审批、网络和进程树控制。
3. **产品完整性**：认证、模型发现、配置管理、多 Agent 操作面、后台终端和跨客户端一致体验。
4. **生态与交付**：插件市场、MCP OAuth、云任务、GitHub/Slack 集成、安装升级和企业控制面。

因此，当前最准确的定位是：

> **本地 Codex 工程核心：接近基线完成；本地 Codex 产品：Beta；完整 Codex 生态：仍有显著距离。**

## 2. “完美 Codex”的三层目标

“完美”不能只按命令数量判断，应分成三个边界不同的目标。

### 2.1 完整本地 Codex

这是 HekGemi 最应该先达到的目标：

- 本地 TUI、CLI、IDE/桌面客户端共享同一个权威 App Server。
- Thread 可以长期运行、退出客户端后继续、重新连接后无损恢复。
- 模型、工具、审批、沙箱、Git、Review、Compaction 和多 Agent 全部闭环。
- 在 Linux、WSL、Windows 上有可重复的安装、升级、诊断和回归测试。

### 2.2 完整个人开发产品

在完整本地 Codex 之上增加：

- 成熟的桌面与 IDE 交互。
- Skills、Hooks、MCP、Plugins、Browser 和 Automations 的管理界面。
- 后台任务、通知、工作树、Review 和多 Agent 的完整操作面。
- 稳定的模型选择、认证、配额、成本和错误恢复体验。

### 2.3 完整 Codex 生态

这是最大的范围，包含：

- 云端并行任务、云环境、远程工作树和本地应用云端 diff。
- GitHub 自动 Review、Slack 等连接器以及插件市场分发。
- 组织级 RBAC、审计、合规日志、托管配置、数据保留和区域控制。
- 签名安装包、自动更新、发布通道、遥测和支持体系。

如果当前目标是“做出最好用的开源本地 Codex”，应先完成 2.1，再选择性进入 2.2；不应立刻复制 2.3 的全部云和企业能力。

## 3. 当前能力成熟度

| 领域 | 当前判断 | 已有基础 | 距离完整的主要缺口 |
|---|---|---|---|
| Core Agent/Responses | **基线完成** | 原生完成、工具、SSE、状态模式、结构化输入 | 实模限流、断网、重试、长会话和 provider 差异验收 |
| Thread/Turn/Item/Store | **基线完成** | canonical 事件、SQLite/JSONL、Resume、Fork、Compaction | daemon 重启、cursor 重连、多客户端和 Exactly-once |
| TUI | **Beta 可用** | 历史 Thread、专属 Cell、审批、diff、状态、steer | 长任务、窄屏/resize、超长输出、可访问性和人工 soak |
| App Server | **功能路径存在** | stdio、Unix、WebSocket、JSON-RPC、类型生成 | 长期权威进程、客户端重连、背压、鉴权和兼容治理 |
| 沙箱与审批 | **基线可用** | 三档权限、审批、平台 fallback、degraded 状态 | 所有子进程入口覆盖和真实逃逸/网络/取消测试 |
| Git/Review/Worktree | **功能路径存在** | diff、变更操作、结构化 finding、Agent worktree | 冲突恢复、可视化 Review、行级反馈和云 diff 流程 |
| 多 Agent | **功能路径存在** | child Thread、深度/并发限制、独立 worktree | 切换、查看、steer、stop、审批来源和汇总体验 |
| Skills/Hooks/AGENTS | **基础可用** | 指令发现、Skill 渐进加载、Hooks | 管理 UI、信任解释、调试、版本和跨客户端一致性 |
| MCP/Plugins | **基础可用** | MCP transport、tool、状态、本地插件 | OAuth、安装/升级/卸载、市场、策略和插件 UI |
| 后台终端/自动化 | **框架或 Beta** | PTY/session、terminate、持久任务路径 | attach/input/resize UI、重启恢复、通知和失败重试 |
| Web/桌面/IDE | **框架或 Beta** | React、Tauri、VS Code 客户端代码 | 发布级 UX、签名安装包、升级、跨端一致验收 |
| 云端与连接器 | **大部分未闭环** | 少量接口或扩展入口 | 云任务、GitHub/Slack、连接器授权和云环境 |
| 企业与发布 | **明显缺失** | doctor、基础 telemetry | RBAC、审计、托管策略、合规、签名发布和支持体系 |

## 4. P0：成为可靠的本地 Codex

下面这些不是“锦上添花”，而是从可演示产品走向可信工具的必要条件。

### 4.1 长期权威 App Server

当前 TUI 会启动并持有 stdio App Server 子进程。客户端退出时，服务端生命周期也随之结束。

需要补齐：

- App Server 能以 daemon/前台服务独立运行。
- TUI、IDE、桌面客户端都可以连接同一个服务端，而不是各自创建状态孤岛。
- 支持 cursor 增量重放；重连不能重复 Item、漏 delta 或重新执行工具。
- 客户端退出后活动 Turn 继续运行。
- 连接恢复后重新呈现 active Item、pending approval、后台终端和子 Agent。
- WebSocket/Unix socket 有健康检查、鉴权、背压、超载和关闭语义。

验收标准：

1. Turn 运行时强制关闭 TUI。
2. App Server 和 Turn 保持运行。
3. 新 TUI 连接同一个 Thread。
4. transcript 无重复、工具副作用只发生一次、审批状态准确。

官方 Codex App Server 已把初始化、Thread/Turn/Item 生命周期、远程连接和多种 transport 作为正式集成边界；HekGemi 应继续沿这条边界收敛，而不是在各客户端中增加补丁。参见 [Codex App Server](https://learn.chatgpt.com/docs/app-server.md)。

### 4.2 真实模型、认证和模型发现

当前配置可以指定 provider/model，但还缺完整产品体验：

- ChatGPT OAuth、device auth、API key 登录和 logout。
- 远端/本地模型目录发现、刷新和 capability 展示。
- 模型不可用时，在开始 Turn 前给出可操作错误，而不是等 provider 返回 `model_not_found`。
- 模型选择器显示 reasoning、图片、工具、上下文、service tier 等能力。
- 对 provider 的限流、重试、超时、SSE 中断和错误进行一致分类。
- API key、ChatGPT 账号和本地模型的配置边界清晰。

验收标准：至少用一个真实 Responses 模型连续跑通普通回答、Shell、apply_patch、审批、Review、图片、steer、interrupt、手动/自动 compact、退出和恢复。

### 4.3 崩溃一致性与 Exactly-once

持久化事件存在不等于故障恢复已经安全。仍需验证：

- 在 tool started、文件写入、tool completed、turn completed 的每个边界杀进程。
- 恢复后不能重复执行 Shell、patch、Git push 或外部 MCP 写操作。
- partial delta 可以丢弃或继续，但 canonical completed Item 只能有一个。
- pending approval 的 request、decision 和副作用具备确定顺序。
- SQLite、JSONL rollout 和外部副作用之间有明确恢复策略。

建议引入故障注入测试，而不是通过更多兼容分支吸收不一致数据。

### 4.4 全执行链沙箱和审批

当前需要证明的不只是 Shell 主工具，还包括：

- Git、包管理器和测试进程。
- Hooks 与 Skill 脚本。
- MCP server 启动及其子进程。
- 后台终端、Browser、Computer Use。
- 子 Agent 和它们的 worktree。

必须补的系统测试：

- read-only 写入拒绝。
- workspace-write 越界写拒绝。
- 符号链接、路径规范化和挂载逃逸。
- 网络关闭、域名/方法 allowlist。
- 进程树取消及孤儿进程清理。
- degraded sandbox 明确显示且不能伪装成完整隔离。

官方 Codex 将审批和 OS sandbox 视为两个独立控制面；HekGemi 也应保持这一区分。参见 [Sandbox](https://learn.chatgpt.com/docs/sandboxing.md) 和 [Configuration Reference](https://learn.chatgpt.com/docs/config-file/config-reference.md)。

### 4.5 长会话和 Compaction 质量

当前已经有 token-aware、模型驱动、可持久化 Compaction，但仍需生产级验证：

- 100–500 Turn 的真实模型长会话。
- 连续多次压缩后仍保留目标、约束、已改文件、失败尝试和未完成工作。
- compact 过程中断、失败、重试和恢复。
- 不同 Responses 状态模式在 resume/compact 后不串线。
- 对摘要丢失进行可检测的质量评估，而不只检查结构存在。

## 5. P1：成为完整的本地开发产品

### 5.1 TUI 深层交互

六类专属 Cell 和历史 Thread 已经完成基线，下一步不应继续堆卡片类型，而应解决真实使用摩擦：

- 数万行命令输出的虚拟化、搜索、复制和导出。
- 窄终端、resize、Unicode、Windows Terminal、tmux/SSH 行为。
- 键盘焦点、鼠标、screen reader 和高对比度。
- diff 文件树、逐文件展开、行级反馈、stage/unstage/revert。
- 后台终端与子 Agent 的可见状态入口。
- pending approval 明确显示来源 Thread/Agent，并能跳转过去。
- raw/diagnostic 模式能够导出调试包，而不是只在屏幕显示大型对象。

### 5.2 多 Agent 操作面

官方 Codex 的多 Agent 不只是“能够 spawn”：用户可以查看 agent thread、切换、等待、steer、stop，并识别来自非当前 Agent 的审批。

HekGemi 需要补齐：

- `/agent` 从只列出升级为 inspect/switch/steer/stop/close。
- Active/Done 列表、父子关系、模型、状态、耗时和 token。
- 写 Agent 的 worktree 分配、冲突检测、合并和清理。
- 子 Agent pending approval 的来源标签和跳转。
- 父 Agent 汇总结果的确定顺序和失败策略。
- 自定义 Agent 文件、模型/reasoning/sandbox 覆盖和 UI 选择。

参见官方 [Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents.md)。

### 5.3 配置、功能开关和诊断

当前已有分层配置与 workspace trust，但距离完整 CLI 仍缺：

- 通用 `-c key=value` 临时覆盖。
- `--add-dir` 多工作区授权。
- `--strict-config` 和未知字段诊断。
- feature list/enable/disable。
- model reasoning effort/summary、service tier/fast mode 的可见设置。
- web search 模式、本地 OSS provider 和 provider 选择器。
- 配置来源解释、冲突展示和安全敏感项提示。

官方基线参见 [Config basics](https://learn.chatgpt.com/docs/config-file/config-basic) 和 [CLI command reference](https://learn.chatgpt.com/docs/developer-commands.md?surface=cli)。

### 5.4 CLI 命令完整性

HekGemi 已有 `tui`、`exec`、`resume`、`fork`、`archive`、`review`、`doctor`、Thread 管理和 App Server，但完整 Codex CLI 还包括以下产品入口：

| 缺口 | 价值 |
|---|---|
| `login/logout` | 正式认证生命周期 |
| `unarchive/delete` | 完整 Thread 生命周期 |
| `completion` | Bash/Zsh/Fish/PowerShell 补全 |
| `features` | 功能开关发现与持久化 |
| `sandbox` | 独立验证沙箱命令 |
| `execpolicy` | 规则判断和调试 |
| `mcp add/remove/login/logout` | MCP 管理与 OAuth |
| `mcp-server` | 让其他 Agent 把 HekGemi 当 MCP 服务使用 |
| `plugin install/remove/marketplace` | 插件分发和升级 |
| `apply` | 应用云端任务生成的 diff |
| `update` | 安装版本检查和升级 |
| `debug models/prompt-input/app-server` | 可支持的诊断入口 |

这些命令不应一次性全做。优先顺序应是 `login/logout`、`unarchive/delete`、`completion`、`features`、`sandbox`，然后才是云端相关命令。

### 5.5 协议完整性和版本治理

- 与选定的 `openai/codex` app-server 版本生成机器化 diff。
- 稳定、实验和不支持字段分层；实验字段需要 capability opt-in。
- Thread/Turn/Item、审批、Review、Compaction、MCP elicitation 全部强类型。
- 初始化握手包含客户端身份、平台和 capability。
- 每个客户端运行同一批 canonical event fixtures。
- 版本升级必须给出迁移说明，不能静默改变 wire 语义。

## 6. P2：生态、跨端与自动化

### 6.1 Skills、Hooks、MCP 和 Plugins

当前功能路径存在，但完整产品还需要：

- Skill/Plugin 的安装、卸载、升级、启用、禁用和版本锁定。
- 本地、项目和组织级 marketplace。
- MCP OAuth、token 生命周期、elicitation 和授权 UI。
- Tool safety annotations 与审批策略一致。
- Plugin 中 Skills、Hooks、MCP、Apps、assets 的统一生命周期。
- 插件信任、签名、来源和更新安全。
- 故障隔离：一个坏插件不能拖垮 App Server。

参见 [Build plugins](https://learn.chatgpt.com/docs/build-plugins.md)、[Build skills](https://learn.chatgpt.com/docs/build-skills.md) 和 [MCP](https://learn.chatgpt.com/docs/extend/mcp.md)。

### 6.2 后台终端与 Automations

需要从“有 session/任务记录”提升为可靠调度系统：

- attach、stdin、resize、terminate 和输出 cursor。
- App Server 重启后恢复可恢复任务，并明确不可恢复任务。
- 定时任务的时区、错过执行、重试、并发、取消和通知。
- 自动化使用独立 worktree，完成后可审查 diff。
- 自动化产生审批时明确失败或转交，不能无限等待。
- 运行历史、结果摘要、耗时和资源使用可查询。

官方产品把 scheduled tasks 视为独立工作流，参见 [Scheduled tasks](https://learn.chatgpt.com/docs/automations.md)。

### 6.3 Web、Tauri 和 VS Code

当前仓库已经有这些客户端框架，但发布级要求包括：

- 三端共享协议、reducer、命令元数据和错误语义。
- IDE 选区、诊断、文件引用和行级 Review 的完整交互。
- 桌面端 Thread 列表、diff、终端、设置和通知。
- Web 客户端的鉴权、CORS、CSRF、断线和版本兼容。
- Tauri 签名、自动更新、崩溃报告和权限声明。
- 跨端切换同一 Thread 后状态一致。

### 6.4 Browser 与 Computer Use

- Prompt injection 防护和不可信内容标记。
- 导航域名、下载、上传、登录和敏感动作审批。
- 浏览器 session 隔离和凭据边界。
- 截图、DOM、console、network 的可复现 artifact。
- Computer Use 必须保持显式实验开关和敏感动作确认。

## 7. P3：云端与企业级能力

如果目标真的是覆盖完整 Codex 生态，还需要：

### 7.1 云任务和连接器

- 托管云环境和 setup scripts。
- 多任务并行执行、云 worktree 和结果同步。
- 把云任务 diff 安全应用到本地。
- GitHub PR 自动 Review 和 `@Codex` 触发。
- Slack、Drive、Notion 等连接器授权和数据访问边界。
- 云端网络 allowlist、Secrets 和环境快照。

### 7.2 企业控制面

- SSO、SCIM、MFA 和组织/项目 RBAC。
- 管理员托管配置与用户配置优先级。
- Audit/Compliance logs、导出和保留策略。
- 数据驻留、零数据保留和组织级遥测策略。
- Plugin、Skill、MCP、网络和模型 allow/deny policy。
- 已知客户端身份、attestation 和远程 App Server 认证。

这些能力需要服务端和组织基础设施，不能只靠本地 TUI 补齐。

## 8. 发布质量差距

即使所有功能都有代码路径，没有下面这些仍不能称为“完美产品”：

### 8.1 测试

- 真实 OpenAI Responses 的可重复 smoke suite。
- 24–72 小时 App Server/长会话 soak。
- 断网、限流、磁盘满、SQLite 锁、进程崩溃和升级故障注入。
- Linux、WSL、Windows、macOS 的平台矩阵。
- 不同终端、shell、编码和大仓库测试。
- 安全逃逸、prompt injection、MCP 恶意服务和插件供应链测试。

### 8.2 性能

- TUI 大 transcript 虚拟化和增量渲染。
- Store 索引、归档和长期数据库维护。
- Event cursor、WebSocket 队列和慢客户端背压。
- 工具输出截断、artifact 存储和内存上限。
- 首 token、工具调度、恢复和 Thread 切换延迟指标。

### 8.3 安装和升级

- 单一稳定安装方式和版本输出。
- 数据库与协议迁移、降级策略和备份恢复。
- 签名二进制/安装包、SBOM 和依赖扫描。
- 自动更新或明确的升级命令。
- Release channel、changelog 和兼容期策略。

### 8.4 可观测性和支持

- 结构化日志、trace、metrics 和脱敏规则。
- 一键导出不含密钥的诊断包。
- 错误码与用户可操作建议。
- 崩溃恢复、反馈入口和问题关联 Thread ID。

## 9. 推荐路线图

### 阶段 A：可信的本地 TUI

只做四件事：

1. 长期 App Server + cursor 重连。
2. 真实模型认证、发现和端到端 smoke。
3. 全执行链沙箱/审批覆盖。
4. 崩溃注入与长会话 soak。

结束标志：关闭并重新打开 TUI 不会中断 Turn、重复副作用或丢失审批；真实模型主链稳定通过。

### 阶段 B：完整本地 Codex

1. 多 Agent inspect/switch/steer/stop。
2. 后台终端完整操作面。
3. 配置、模型、feature 和认证 UI/CLI。
4. TUI 长输出、diff、窄屏和可访问性。
5. 协议 diff 和跨客户端 fixture。

结束标志：TUI、VS Code 和桌面端能稳定连接同一个 Thread，行为和状态一致。

### 阶段 C：可扩展个人产品

1. MCP OAuth 和管理界面。
2. Plugin marketplace 与安全升级。
3. Automations 可靠调度。
4. Browser/Computer Use 安全闭环。
5. 签名安装包与自动更新。

### 阶段 D：云和企业生态

只有确认产品目标需要时，再投入云任务、连接器、GitHub 自动 Review、RBAC、审计和合规。

## 10. 不应该优先做的事情

- 像素级复刻 Codex 配色和动画。
- 在 daemon、真实模型和沙箱未闭环前继续增加大量 slash command。
- 为了“兼容旧数据”保留会生成重复 canonical Item 的 fallback。
- 在客户端修复 Core 生命周期错误。
- 用测试 mock 代替真实进程、真实 Store、真实终端和真实 provider 验收。
- 同时铺开 TUI、Web、Tauri、VS Code、云端和企业功能而没有统一协议基线。

## 11. 可以称为“完整本地 Codex”的验收清单

必须同时满足：

- [ ] App Server 独立存活，客户端退出不终止活动 Turn。
- [ ] TUI/IDE/桌面端可以重连同一个 Thread，并从 cursor 增量恢复。
- [ ] Assistant、Command、File Change、Reasoning、Review、Approval、Compaction 永不重复投影。
- [ ] Shell、patch、Git、MCP、Hooks、后台终端和子 Agent 副作用只执行一次。
- [ ] 所有主要执行入口经过同一沙箱、审批、网络和进程树控制。
- [ ] 真实 Responses 主链覆盖成功、限流、断网、中断、重试和 compact。
- [ ] 多次 compaction 和 100+ Turn 后仍保留关键任务状态。
- [ ] 多 Agent 可查看、切换、steer、停止，并准确显示审批来源。
- [ ] 配置、认证、模型 capability、usage 和错误均可解释。
- [ ] Linux/WSL/Windows 的安装、升级、迁移和回滚经过验证。
- [ ] 协议差异、实验 capability 和不支持字段均机器可检查。
- [ ] 关键故障可以通过 doctor/诊断包定位，不需要直接翻数据库。

## 12. 当前最重要的下一步

如果只选一个下一阶段，应该是：

> **实现独立长期 App Server、TUI cursor 重连和真实 Responses 故障恢复，并用进程杀死测试证明工具副作用不会重放。**

这是当前最大结构性差距。完成它后，HekGemi 才会从“功能丰富的本地 Agent/TUI”跨入“可长期依赖的 Codex 式开发产品”。

## 13. 证据与参考

### HekGemi 本地证据

- 使用和命令：[命令使用与可用性说明](./2026-07-22-HekGemi-命令使用与可用性说明.md)
- 旧 Goal 总结：[Goal 完成总结与 Codex CLI 差距清单](./2026-07-22-HekGemi-Goal完成总结与Codex-CLI差距清单.md)
- 功能矩阵：`docs/architecture/codex-parity.md`
- Core Agent：`src/minisweagent/agents/codex.py`
- Runtime/Store：`src/minisweagent/runtime/`
- App Server：`src/minisweagent/app_server.py`
- TUI：`src/minisweagent/tui.py`
- 协议与生成器：`protocol/`、`scripts/generate_protocol_types.py`
- 客户端：`frontend/`、`frontend/src-tauri/`、`vscode-extension/`
- 自动化测试：`tests/codex/`、`tests/runtime/`

### OpenAI 官方基线

- [Codex CLI command reference](https://learn.chatgpt.com/docs/developer-commands.md?surface=cli)
- [Codex App Server](https://learn.chatgpt.com/docs/app-server.md)
- [Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents.md)
- [Configuration Reference](https://learn.chatgpt.com/docs/config-file/config-reference.md)
- [Sandbox](https://learn.chatgpt.com/docs/sandboxing.md)
- [Best practices](https://learn.chatgpt.com/guides/best-practices.md)
- [Build plugins](https://learn.chatgpt.com/docs/build-plugins.md)
- [Build skills](https://learn.chatgpt.com/docs/build-skills.md)
- [Model Context Protocol](https://learn.chatgpt.com/docs/extend/mcp.md)
- [Scheduled tasks](https://learn.chatgpt.com/docs/automations.md)

官方资料用于定义当前 Codex 产品基线；HekGemi 状态判断仍以本仓库实际代码和验证结果为准。
