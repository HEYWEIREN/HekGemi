# Responses-first CodexAgent

`CodexAgent` 是一套需要显式启用的 Agent 循环。现有的 `DefaultAgent`、`mini.yaml`、CLI 默认行为以及 1.1 版轨迹格式均保持不变。

使用内置配置启动：

```bash
mini --config codex.yaml --model <provider/model> --task "..."
```

模型传输层使用 `litellm.responses`，因此仍可使用 LiteLLM 的 `api_base`、provider 前缀以及其他模型参数。默认采用无状态重放并设置 `store: false`；reasoning、message 和 function call 等输出项会完整保存在本地轨迹中。

如需启用服务端状态续接，必须同时显式配置以下两项：

```yaml
model:
  state_mode: previous_response_id
  capabilities:
    previous_response_id: true
```

CodexAgent 以 function tools 的形式提供 `shell`、`read_file`、`list_files`、`search_files`、`apply_patch`、Git 检查和 `submit`。只读操作可以自动执行；写入、命令执行和网络操作遵循所配置的权限策略。`/plan` 会把运行中的 Agent 切换为只读模式，`/work` 会恢复工作模式。工作台通过 `POST /api/runs/{id}/command` 提供相同的模式切换命令。

设置 `agent.session_path` 后，将启用仅追加的 2.0 版事件记录和 checkpoint；设置 `agent.resume: true` 可从最近一次 checkpoint 恢复。流式响应需要同时通过 `agent.streaming` 和模型能力声明显式启用。

本地工作台默认仍选择 Default Agent。只有在启动任务时主动选择 **Codex / Responses**，才会使用新的 Agent 路径。

测试分为相互独立的层级：

```bash
pytest -m 'not slow and not integration and not live'  # 无凭据核心测试
pytest -m integration                                  # 本地或容器集成测试
pytest -m live tests/live                              # 仅测试显式配置的真实端点
```
