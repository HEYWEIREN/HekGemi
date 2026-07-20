# mini-SWE-agent 概览（mini-SWE-agent overview）

- mini-SWE-agent 实现了一个 AI 软件工程智能体（AI software engineering agent），用于解决 GitHub issue 及类似的编程挑战。
- 该项目的理念是写出最简单、最小巧、最易读的 Agent。

项目结构（project structure）如下：

```bash
minisweagent/__init__  # Protocols/interfaces for all base classes
minisweagent/agents  # Agent control flow & loop
minisweagent/environments  # Executing agent actions
minisweagent/models  # LM interfaces
minisweagent/run  # Run scripts that serve as an entry point
```

代码块中的英文注释对应含义：

- `minisweagent/__init__`：所有基类的 Protocol/interface；
- `minisweagent/agents`：Agent 的 control flow 与 loop；
- `minisweagent/environments`：执行 Agent action；
- `minisweagent/models`：语言模型（LM）接口；
- `minisweagent/run`：作为入口点（entry point）的运行脚本。

- 项目采用多态（polymorphism）：每个具体类都应保持简单，同时项目会提供可替换的实现。
- 每一种用例都应从 run script 开始，由该脚本选择要运行的 Agent、Environment 和 Model 类。

# 风格指南（Style guide）

1. 目标版本为 Python 3.10 或更高版本。
2. Python 代码应使用类型标注（type annotations）。使用 `list`，不要使用 `List`。
3. 使用 `pathlib`，不要使用 `os.path`。优先使用 `Path.read_text()`，不要使用 `with ...open()` 结构。
4. 使用 `typer` 添加接口。
5. 尽量减少代码注释，只在逻辑特别复杂、确有必要的地方添加说明。
6. 除非收到明确要求，否则不要向 README 追加内容。
7. 使用 `jinja` 格式化模板。
8. 使用 `dataclass` 保存和跟踪配置。
9. 除非收到明确要求，否则不要捕获异常。
10. 代码应简洁、短小、最小化。
11. 大多数情况下，不要仅仅为了把变量传给函数而先初始化变量；应直接把表达式传给函数。
12. 并非所有异常都必须捕获。异常是向用户呈现问题的有效方式。
13. 本仓库推崇最小化代码。请尽可能保持简洁。

以下是规则 11 的示例：

```python
# bad
a = func()
Class(a)

# good
Class(func())
```

其中 `bad` 表示不推荐写法，`good` 表示推荐写法；代码和标识符保持原文。

## 测试风格（Test style）

1. 使用 `pytest`，不要使用 `unittest`。
2. <IMPORTANT>不要 mock/patch 任何没有被明确要求 mock/patch 的对象。</IMPORTANT>
3. 避免编写没有实际价值的 trivial test。每个测试都应覆盖至少一个、最好多个潜在故障点。
4. 不要把类似 `a=func()\n assert a=b` 的代码拆成多行；应直接写成 `assert func() == b`。
5. `pytest.mark.parametrize` 的第一个参数必须是 tuple，不能是 string 或 list；第二个参数必须是 list，不能是 tuple。

以下是规则 4 的示例：

```python
# bad
result = func()
assert result == b

# good
assert func() == b
```

# 提交消息（Commit messages）

提交消息应使用以下格式：

- `ci: description`：所有与测试、GitHub workflow 等有关的修改；
- `dev: description`：开发相关修改，包括 Cursor 或 Claude 规则更新；
- `fix(component): description`：bug fix；
- `feat(component): description`：新功能（feature）；
- `enh(component): description`：功能增强（enhancement）；
- `docs: description`：文档修改；
- `ref(component): description`：重构（refactoring）；
- `chore: description`：维护任务，例如 pre-commit hook、import 等。

通常，`description` 应强调修改的意图（intent），而不是实现细节（implementation details）。

## 风格备注（Style notes）

<IMPORTANT>不要在 commit message 或 trailer 中添加 `Co-authored-by: Cursor`。</IMPORTANT>

## 代码审查（Reviewing）

准备 commit message 时，应标出提交前必须处理的 critical issue。不要把风格问题或轻微修改列为 critical issue。

应标出以下问题：

- 任何可能以非预期方式触发未捕获异常（unhandled exception）的代码；
- 任何逻辑上错误或不一致的内容；
- 对 Protocol/interface 作出 breaking change，却没有同步更新对应实现。

以下风格问题应标记为 minor：

- import 没有位于文件顶部。

## 组件名称（Components）

使用 `fix`、`feat`、`enh` 和 `ref` 时，应在括号中使用以下 component 名称：

- `models`：Model 接口修改，包括 LiteLLM、Anthropic、OpenAI、Portkey、OpenRouter；
- `agents`：Agent 类修改，包括 default、interactive、multimodal；
- `env`：Environment 修改，包括 Docker、local、Singularity、Bubblewrap、SWE-ReX；
- `config`：配置文件或配置处理逻辑修改；
- `run`：运行脚本修改，包括 `mini`、`hello_world`；
- `benchmarks`：benchmark runner 修改，包括 SWE-bench、Inspector；
- `cli`：CLI 参数处理修改；
- `deps`：依赖项更新。
