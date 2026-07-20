# 快速入门（Quick start）

!!! tip "安装选项（Installation Options）"

    === "pip"

        使用 pip 将 `mini` 安装到当前环境：

        ```bash
        pip install mini-swe-agent
        ```

        然后试用命令行界面（command line interface）：

        ```bash
        mini  # CLI
        mini-extra  # extra utilities
        ```

    === "uv（隔离环境，isolated）"

        使用 `uv`/`uvx`（[安装说明（installation）](https://docs.astral.sh/uv/getting-started/installation/)）直接运行 `mini` CLI。
        如果你只需要 CLI、不需要 Python bindings，可以选择这种方式；`mini` 会被安装到匿名虚拟环境中。

        快速安装并运行（Quickly install + run）：

        ```bash
        uvx mini-swe-agent  # CLI
        uvx --from mini-swe-agent mini-extra  # extra utilities
        ```

        永久安装（Permanently install）：

        ```bash
        uv tool install mini-swe-agent
        # then
        mini  # CLI
        mini-extra  # extra utilities
        ```

    === "pipx（隔离环境，isolated）"

        使用 pipx（[安装说明（installation）](https://pipx.pypa.io/stable/installation/)）直接运行 `mini` CLI。
        如果你只需要 CLI、不需要 Python bindings，可以选择这种方式；`mini` 会被安装到匿名虚拟环境中。

        快速安装并运行（Quick install + run）：

        ```bash
        # CLI
        pipx run mini-swe-agent
        # Extra utilities
        pipx run --spec mini-swe-agent mini-extra
        ```

        或进行永久安装（persistent installation，推荐）：

        ```bash
        pipx install mini-swe-agent
        # then
        mini  # CLI
        mini-extra  # extra utilities
        ```

        如果安装后无法立即调用命令，可能还需要运行 `pipx ensurepath`。

    === "从源码安装/开发环境（From source/dev）"

        如果需要参与开发或自定义 Agent：

        ```bash
        git clone https://github.com/SWE-agent/mini-swe-agent.git
        cd mini-swe-agent
        pip install -e .
        ```

        然后运行：

        ```bash
        mini  # CLI
        mini-extra  # extra utilities
        ```

        也可以选择一个[运行脚本（run script）](https://github.com/SWE-agent/mini-swe-agent/tree/main/src/minisweagent/run)：

        ```bash
        python src/minisweagent/run/hello_world.py
        ```

        如果准备参与贡献，还应安装开发依赖（dev dependencies）和 `pre-commit` hook：

        ```bash
        pip install -e '.[dev]'
        pip install pre-commit && pre-commit install
        ```

        要检查安装是否正确，可以在仓库根目录运行 `pytest -n auto`。该命令会并行执行全部测试，预计需要约 3 分钟。

        另请注意，仍有部分额外依赖（extra dependencies）默认不会安装，基本上就是位于 `.../extra/...` 目录下的内容。如果确实需要安装最完整的软件包，可以运行 `pip install -e '.[full]'`。

!!! note "更新日志（Changelog）"

    如需了解近期改动，请查看 [GitHub release notes](https://github.com/SWE-agent/mini-swe-agent/releases)。

!!! info "正在升级到 v2？（Upgrading to v2?）"

    请查看 [v2 迁移指南（v2 migration guide）](advanced/v2_migration.md)，了解全部变化以及代码升级方法。

!!! example "Prompt 示例（Example Prompts）"

    可以使用以下示例 Prompt 试用 mini-SWE-agent：

    - 在 `sudoku` 文件夹中使用 Python 实现一个 Sudoku solver。确保代码库采用模块化设计，并通过 pytest 得到充分测试。
    - 请在当前项目中运行 pytest，找出失败的 unittest 并帮助我修复。务必对最终解决方案进行测试。
    - 请添加简短的 docstring 和 type hint，帮助我完善代码库的文档与类型标注。

## 模型（Models）

!!! note "首次运行 `mini` 时应完成模型设置（Models should be set up the first time you run `mini`）"

    * 如果错过了 setup wizard，只需运行 `mini-extra config setup`。
    * 如需更多信息，请查看[模型设置快速入门（model setup quickstart）](models/quickstart.md)。
    * 如果需要使用本地模型（local models），请查看这份[指南（guide）](models/local_models.md)。

    提示（Tip）：模型名称中应始终包含 provider，例如 `anthropic/claude-...`。

!!! success "应该使用哪个模型？（Which model to use?）"

    对于大多数任务，我们推荐使用 `anthropic/claude-opus-4-6-20260205`。
    对于 OpenAI 模型，我们推荐使用 `openai/gpt-5.4` 或 `openai/gpt-5.4-mini`。
    你可以在 [SWE-bench（仅 Bash，bash-only）](https://swebench.com)排行榜中查看不同模型的得分。
