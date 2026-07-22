# HekGemi Codex 对齐实施状态

> 更新时间：2026-07-21  
> 判定标准：功能和工作流优先；测试只保证关键路径，不以 soak、穷举故障注入或严格视觉复刻阻塞实现。

## 总体结论

P1–P9 已按“本地 Codex 产品功能尽量齐全”的标准形成可运行基线。所有客户端共享 ThreadManager、ThreadStore 和 AppServer；没有为 CLI、Web、桌面或 IDE 建立第二套 Agent 状态机。

## 已完成

- P1：Thread/Turn/Item、SQLite/JSONL、恢复、分叉、归档、目标、压缩、事件回放和三种 app-server transport。
- P2：原生 Responses、SSE、三种状态模式、本地 fallback、reasoning/incomplete/usage、并行 tool call 保序和安全边界压缩。
- P3：三档 sandbox、平台 backend/降级提示、网络与 secret 过滤、once/turn/thread 审批、权限切换和进程树取消。
- P4：TOML 分层、workspace trust、AGENTS 刷新、五类 Hooks、渐进 Skills、MCP、Plugins 和 `hekgemi import codex`。
- P5：Textual TUI、主要 slash commands，以及 exec/resume/fork/review/archive/doctor/app-server 非交互命令。
- P6：React JSON-RPC 客户端、Tauri 桌面包装和 VS Code 扩展；三端可继续同一个 Thread。
- P7：Git 操作、独立 reviewer、结构化 finding、一级子 Agent、并行审查和写 Agent 独立 worktree。
- P8：后台 PTY、持久定时任务、Playwright 浏览器、附件/图片、Experimental Computer Use 和 opt-in Memory。
- P9：OpenTelemetry seam、完整 doctor、feature maturity、协议 capability negotiation 和桌面/IDE 构建入口。

## 必要验证

- Python Ruff：通过。
- Codex/runtime/Web 聚焦回归：`53 passed`。
- React production build：通过。
- P3–P9 runtime smoke：Thread、child agent、后台终端、Memory、capability maturity 通过。
- `git diff --check`：通过。

## 已知限制（不阻塞功能完成）

- 当前 WSL 未安装 bubblewrap，因此 `workspace-write/read-only` 会明确报告 degraded；安装 bwrap 后自动启用内核级隔离。
- macOS Seatbelt 和 Linux bubblewrap 已有 backend；Windows 当前以本地/进程树降级路径工作，未实现完整受限令牌安全硬化。
- Playwright 浏览器需要用户安装 Playwright 及 Chromium；未安装时 RPC 返回清晰错误。
- MCP 完整 OAuth 登录 UI、插件 Git marketplace 搜索、Tauri/VS Code 签名发布仍属于发布增强，不影响本地功能路径。
- TUI/桌面/IDE 已覆盖主工作流，但未追求 Codex 的像素级界面和全部快捷键。
- 未执行 24 小时 soak、1,000 Thread 性能压测或全平台穷举故障注入；这些按用户要求不作为功能完成门槛。

