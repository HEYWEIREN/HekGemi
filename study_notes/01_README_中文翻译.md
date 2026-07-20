<div align="center">
<a href="https://mini-swe-agent.com/latest/"><img src="https://github.com/SWE-agent/mini-swe-agent/raw/main/docs/assets/mini-swe-agent-banner.svg" alt="mini-swe-agent banner" style="height: 7em"/></a>
</div>

# 最小化的 AI 软件工程智能体（The minimal AI software engineering agent）

📚 [mini-swe-agent 现已为 Ramp SWE-Bench 提供支持（mini-swe-agent now powers Ramp SWE-Bench）](https://labs.ramp.com/swebench)<br/>
📚 [mini-swe-agent 在 DeepSWE 上击败 Claude Code 和 Codex（mini-swe-agent beats Claude Code and Codex on DeepSWE）](https://deepswe.datacurve.ai/blog#evaluation-harness)<br/>
📚 [在全新且极具挑战性的基准 ProgramBench 上运行 mini-swe-agent（Run mini-swe-agent on ProgramBench）](https://mini-swe-agent.com/latest/usage/programbench/)<br/>
📚 [构建最小化 AI 智能体的新教程（New tutorial on building minimal AI agents）](https://minimal-agent.com/)

[![文档（Docs）](https://img.shields.io/badge/Docs-green?style=for-the-badge&logo=materialformkdocs&logoColor=white)](https://mini-swe-agent.com/latest/)
[![Slack](https://img.shields.io/badge/Slack-4A154B?style=for-the-badge&logo=slack&logoColor=white)](https://join.slack.com/t/swe-bench/shared_invite/zt-36pj9bu5s-o3_yXPZbaH2wVnxnss1EkQ)
[![PyPI 版本（PyPI - Version）](https://img.shields.io/pypi/v/mini-swe-agent?style=for-the-badge&logo=python&logoColor=white&labelColor=black&color=deeppink)](https://pypi.org/project/mini-swe-agent/)

> [!WARNING]
> 这是 **mini-swe-agent v2**。请阅读[迁移指南（migration guide）](https://mini-swe-agent.com/latest/advanced/v2_migration/)。如需查看上一版本，请访问 [v1 分支（v1 branch）](https://github.com/SWE-agent/mini-swe-agent/tree/v1)。

2024 年，我们构建了 [SWE-bench](https://github.com/swe-bench/SWE-bench) 和 [SWE-agent](https://github.com/swe-agent/swe-agent)，并助推了 Coding Agent 革命的兴起。

现在我们提出一个问题：**如果把 Agent 简化 100 倍，却仍能取得几乎同样好的效果，会怎样？（What if our agent was 100x simpler, and still worked nearly as well?）**

`mini` 具有以下特点：

- **广泛采用（Widely adopted）**：已被 Meta、NVIDIA、Essential AI、IBM、Nebius、Anyscale、普林斯顿大学、斯坦福大学等众多机构采用。
- **极简（Minimal）**：[Agent 类（agent class）](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/agents/default.py)只有大约 100 行 Python 代码；再加上少量[环境（environment）](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/environments/local.py)、[模型（model）](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/models/litellm_model.py)和[运行脚本（run script）](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/run/hello_world.py)代码——没有复杂花哨的依赖！
- **高性能（Performant）**：在 [SWE-bench Verified 基准](https://www.swebench.com/)上的得分超过 74%，启动速度也远快于 Claude Code。
- **易部署（Deployable）**：支持**本地环境（local environments）**、**Docker/Podman**、**Singularity/Apptainer**、**Bubblewrap**、**Contree** 等环境。
- **兼容性强（Compatible）**：可通过 **LiteLLM**、**OpenRouter**、**Portkey** 等接入各种模型；支持 `/completion`、`/response` endpoint 以及 interleaved thinking 等能力。
- 由普林斯顿大学和斯坦福大学团队打造；该团队也是 [SWE-bench](https://swebench.com)、[SWE-agent](https://swe-agent.com) 等项目的开发者。
- **经过测试（Tested）**：[![Codecov](https://img.shields.io/codecov/c/github/swe-agent/mini-swe-agent?style=flat-square)](https://codecov.io/gh/SWE-agent/mini-swe-agent)

<details>

<summary>更多动机：研究视角（More motivation — for research）</summary>

[SWE-agent](https://swe-agent.com/latest/) 在 2024 年推动了 AI Agent 的发展。当时，我们非常重视 Agent 的工具（tools）和专用接口（special interfaces）。

然而一年之后，随着语言模型（LMs）能力不断增强，构建一个实用 Agent 已经不再需要其中许多机制。事实上，`mini` Agent：

- **除 Bash 外没有任何工具（Does not have any tools other than bash）**——它甚至不需要使用语言模型的工具调用接口（tool-calling interface）。这意味着它几乎可以搭配任何模型运行。在沙箱环境中也无须额外安装软件包，因为它只需要 Bash。
- **拥有完全线性的历史（Has a completely linear history）**——Agent 每一步所做的事情只是向 `messages` 追加内容。因此，trajectory 与传给语言模型的 messages 并无区别，非常适合调试（debugging）和微调（fine-tuning）。
- **通过 `subprocess.run` 执行 action（Executes actions with `subprocess.run`）**——每个 action 都完全独立，不需要维护一个有状态的 Shell 会话。这样一来，在沙箱中执行 action 十分简单：几乎只需把 `subprocess.run` 换成 `docker exec`，同时也能轻松扩展规模。这一点确实[非常重要（a big deal）](https://mini-swe-agent.com/latest/faq/#why-no-shell-session)。

这些特点让它非常适合作为 baseline system，也适合用于把研究重点放在语言模型本身、而不是 Agent scaffold 上的系统。

你可以在 [SWE-bench（仅 Bash，bash only）](https://www.swebench.com/)排行榜中查看结果；该排行榜使用 `mini` 评估不同语言模型的性能。

</details>

<details>
<summary>更多动机：工具视角（More motivation — as a tool）</summary>

有些 Agent 是过度拟合的研究产物，另一些则是被 UI 堆得过于庞大的前端怪物。

`mini` 希望成为一个可自由改造的工具（hackable tool），而不是黑箱（black box）：

- 足够**简单（Simple）**，一眼就能理解；
- 足够**方便（Convenient）**，可以用于日常工作流；
- 足够**灵活（Flexible）**，易于扩展。

与其他 Agent（包括我们自己的 [swe-agent](https://swe-agent.com/latest/)）相比，它要简单得多，原因如下：

- **除 Bash 外没有任何工具（Does not have any tools other than bash）**——它甚至不需要使用语言模型的 tool-calling interface。项目不为 Agent 可能执行的每一项操作都实现自定义工具，而是把重点完全放在如何让语言模型充分利用 Shell。想让它完成创建 Pull Request 之类的具体任务？直接让语言模型自己想办法即可，不必花时间在 Agent 中实现对应工具。
- **通过 `subprocess.run` 执行 action（Executes actions with `subprocess.run`）**——每个 action 都完全独立，而不是依赖持续运行的有状态 Shell 会话。这对 Agent 的稳定性[非常重要](https://mini-swe-agent.com/latest/faq/#why-no-shell-session)。
- **拥有完全线性的历史（Has a completely linear history）**——Agent 每一步只会向下一轮传给语言模型的 messages 追加内容。这很利于调试，也便于准确理解语言模型实际收到的 Prompt。

</details>

<details>
<summary>应该使用 SWE-agent 还是 mini-SWE-agent？（Should I use SWE-agent or mini-SWE-agent?）</summary>

通常应把 `mini-swe-agent` 作为默认选择。尤其是在以下场景中：

- 需要一个能够在本地运行的轻量命令行工具（CLI）；
- 需要控制流（control flow）非常简单的 Agent；
- 需要更快、更简单、更稳定的沙箱与 benchmark evaluation；
- 正在进行微调（FT）或强化学习（RL），并且不希望对某种特定 Agent scaffold 产生过拟合。

以下场景更适合使用 `swe-agent`：

- 希望试验多套工具，并为每种工具使用各自的接口；
- 希望试验不同的 history processor。

两者都能提供：

- 在 SWE-Bench 上的优秀表现；
- trajectory browser。

</details>

<table>
<tr>
<td width="50%">
<a href="https://mini-swe-agent.com/latest/usage/mini/"><strong>命令行界面（CLI）</strong></a>（<code>mini</code>）
</td>
<td>
<a href="https://mini-swe-agent.com/latest/usage/swebench/"><strong>批量推理（Batch inference）</strong></a>
</td>
</tr>
<tr>
<td width="50%">

![mini](https://github.com/SWE-agent/swe-agent-media/blob/main/media/mini/gif/mini.gif?raw=true)

</td>
<td>

![swebench](https://github.com/SWE-agent/swe-agent-media/blob/main/media/mini/gif/swebench.gif?raw=true)

</td>
</tr>
<tr>
<td>
<a href="https://mini-swe-agent.com/latest/usage/inspector/"><strong>轨迹浏览器（Trajectory browser）</strong></a>
</td>
<td>
<a href="https://mini-swe-agent.com/latest/advanced/cookbook/"><strong>Python 绑定（Python bindings）</strong></a>
</td>
</tr>
<tr>
<td>

![inspector](https://github.com/SWE-agent/swe-agent-media/blob/main/media/mini/gif/inspector.gif?raw=true)

</td>
<td>

```python
agent = DefaultAgent(
    LitellmModel(model_name=...),
    LocalEnvironment(),
)
agent.run("Write a sudoku game")
```

</td>
</tr>
</table>

## 开始使用（Let's get started!）

**选项 1（Option 1）：** 如果只想试用 CLI，可把软件包安装到匿名虚拟环境中：

```bash
pip install uv && uvx mini-swe-agent
# or
pip install pipx && pipx ensurepath && pipx run mini-swe-agent
```

**选项 2（Option 2）：** 在当前环境中安装 CLI 和 Python bindings：

```bash
pip install mini-swe-agent
mini  # run the CLI
```

**选项 3（Option 3）：** 从源码安装，用于开发环境（developer setup）：

```bash
git clone https://github.com/SWE-agent/mini-swe-agent.git
cd mini-swe-agent && pip install -e .
mini  # run the CLI
```

更多信息请阅读[文档（documentation）](https://mini-swe-agent.com/latest/)：

* [快速入门指南（Quick start guide）](https://mini-swe-agent.com/latest/quickstart/)
* [使用 `mini` CLI（Using the `mini` CLI）](https://mini-swe-agent.com/latest/usage/mini/)
* [全局配置（Global configuration）](https://mini-swe-agent.com/latest/advanced/global_configuration/)
* [YAML 配置文件（YAML configuration files）](https://mini-swe-agent.com/latest/advanced/yaml_configuration/)
* [通过 cookbook 增强能力（Power up with the cookbook）](https://mini-swe-agent.com/latest/advanced/cookbook/)
* [常见问题（FAQ）](https://mini-swe-agent.com/latest/faq/)
* [参与贡献（Contribute!）](https://mini-swe-agent.com/latest/contributing/)

## 署名与引用（Attribution）

如果这个项目对你有帮助，请考虑在工作中引用 [SWE-agent 论文](https://arxiv.org/abs/2405.15793)：

```bibtex
@inproceedings{yang2024sweagent,
  title={{SWE}-agent: Agent-Computer Interfaces Enable Automated Software Engineering},
  author={John Yang and Carlos E Jimenez and Alexander Wettig and Kilian Lieret and Shunyu Yao and Karthik R Narasimhan and Ofir Press},
  booktitle={The Thirty-eighth Annual Conference on Neural Information Processing Systems},
  year={2024},
  url={https://arxiv.org/abs/2405.15793}
}
```

我们的其他项目（Our other projects）：

<div align="center">
  <a href="https://github.com/SWE-agent/SWE-agent"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/sweagent_logo_text_below.svg" alt="SWE-agent" height="120px"></a>
   &nbsp;&nbsp;
  <a href="https://github.com/SWE-agent/SWE-ReX"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/swerex_logo_text_below.svg" alt="SWE-ReX" height="120px"></a>
   &nbsp;&nbsp;
  <a href="https://github.com/SWE-bench/SWE-bench"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/swebench_logo_text_below.svg" alt="SWE-bench" height="120px"></a>
  &nbsp;&nbsp;
  <a href="https://github.com/SWE-bench/SWE-smith"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/swesmith_logo_text_below.svg" alt="SWE-smith" height="120px"></a>
  &nbsp;&nbsp;
  <a href="https://github.com/codeclash-ai/codeclash"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/codeclash_logo_text_below.svg" alt="CodeClash" height="120px"></a>
  &nbsp;&nbsp;
  <a href="https://github.com/SWE-bench/sb-cli"><img src="https://raw.githubusercontent.com/SWE-agent/swe-agent-media/refs/heads/main/media/logos_banners/sbcli_logo_text_below.svg" alt="sb-cli" height="120px"></a>
</div>
