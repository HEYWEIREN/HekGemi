#!/usr/bin/env python3

"""Local HekGemi thread runtime and app-server commands."""

import asyncio
import json
import os
import shutil
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from minisweagent.agents import get_agent
from minisweagent.app_server import AppServer
from minisweagent.browser import BrowserHost
from minisweagent.codex_extensions import browser_tool, load_hook_manager
from minisweagent.codex_policy import ApprovalBroker, ApprovalGrant
from minisweagent.codex_tools import builtin_tools
from minisweagent.diagnostics import run_doctor
from minisweagent.environments import get_environment
from minisweagent.extension_host import ExtensionHost
from minisweagent.git_tools import git_tools
from minisweagent.hekgemi_config import load_config, set_workspace_trust, write_config_values
from minisweagent.models import get_model
from minisweagent.multiagent import thread_agent_tools
from minisweagent.runtime import CodexTurnExecutor, ThreadManager, ThreadStore
from minisweagent.tui import HekGemiTui


def default_home() -> Path:
    return Path(os.getenv("HEKGEMI_HOME", Path.home() / ".hekgemi"))


app = typer.Typer(help="HekGemi local coding agent runtime.", no_args_is_help=True)
import_app = typer.Typer(help="Import configuration and extensions from another local agent.")
app.add_typer(import_app, name="import")
console = Console(highlight=False)


@import_app.command("codex")
def import_codex(
    source: Path = typer.Option(Path.home() / ".codex", "--source"),
    home: Path = typer.Option(None, "--home"),
) -> None:
    """Copy supported AGENTS, Skills, MCP and config values without sharing state directories."""
    destination = home or default_home()
    source = source.expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if (source / "AGENTS.md").is_file():
        shutil.copy2(source / "AGENTS.md", destination / "AGENTS.md")
    if (source / "skills").is_dir():
        shutil.copytree(source / "skills", destination / "skills", dirs_exist_ok=True)
    imported: list[str] = []
    config_path = source / "config.toml"
    if config_path.is_file():
        try:
            import tomllib
        except ModuleNotFoundError:
            import tomli as tomllib
        with config_path.open("rb") as file:
            config = tomllib.load(file)
        values: dict = {}
        if config.get("model"):
            values.setdefault("model", {})["model_name"] = config["model"]
        if config.get("approval_policy"):
            values.setdefault("agent", {})["approval_policy"] = config["approval_policy"]
        if config.get("sandbox_mode"):
            values.setdefault("environment", {})["mode"] = config["sandbox_mode"]
        if values:
            write_config_values(destination, Path.cwd(), values)
            imported.append("config")
        servers = config.get("mcp_servers", {})
        if servers:
            normalized = {}
            for name, server in servers.items():
                normalized[name] = (
                    {"command": [server["command"], *server.get("args", [])]}
                    if server.get("command")
                    else {"url": server["url"]}
                )
            (destination / "mcp-servers.json").write_text(
                json.dumps(normalized, indent=2) + "\n", encoding="utf-8"
            )
            imported.append("mcp")
    console.print(f"Imported AGENTS/Skills and {', '.join(imported) or 'no compatible config'} into {destination}")


def configured_manager(
    home: Path,
    cwd: Path,
    *,
    model_name: str = "",
    profile: str = "",
    interactive_approvals: bool = False,
) -> ThreadManager:
    snapshot = load_config(
        home,
        cwd,
        profile=profile,
        overrides={"model": {"model_name": model_name}} if model_name else None,
    )

    manager_holder: dict[str, ThreadManager] = {}
    browser = BrowserHost()
    approvals = ApprovalBroker(
        (lambda call, tool: ApprovalGrant(typer.confirm(f"Approve {call.name} ({tool.risk})?")))
        if interactive_approvals
        else None
    )

    def factory(thread):
        model_config = dict(snapshot.data["model"])
        if thread.model:
            model_config["model_name"] = thread.model
        model_kwargs = dict(model_config.get("model_kwargs", {}))
        if thread.reasoning_effort or thread.reasoning_summary:
            model_kwargs["reasoning"] = {
                **({"effort": thread.reasoning_effort} if thread.reasoning_effort else {}),
                **({"summary": thread.reasoning_summary} if thread.reasoning_summary else {}),
            }
        if thread.service_tier is not None:
            model_kwargs["service_tier"] = thread.service_tier
        model_config["model_kwargs"] = model_kwargs
        environment_config = dict(snapshot.data["environment"]) | {
            "cwd": thread.cwd,
            "mode": thread.permission_profile,
            "network_access": thread.network_access,
        }
        plugin_roots = [Path(plugin["root"]) for plugin in ExtensionHost(home).plugins()]
        agent_config = dict(snapshot.data["agent"]) | {
            "workspace_root": Path(thread.cwd),
            "global_instructions_root": home,
            "approval_policy": thread.approval_policy,
            "plan_mode": thread.collaboration_mode == "plan",
            "skill_roots": [home / "skills", *(root / "skills" for root in plugin_roots)]
            + (
                [Path(thread.cwd) / ".agents" / "skills", Path(thread.cwd) / ".hekgemi" / "skills"]
                if snapshot.project_trusted
                else []
            ),
        }
        if thread.personality:
            personality = {
                "friendly": "Communicate warmly and supportively while staying precise.",
                "pragmatic": "Be direct, practical, and focused on concrete outcomes.",
            }[thread.personality]
            agent_config["system_template"] = f"{agent_config['system_template']}\n\n{personality}"
        if thread.developer_instructions:
            agent_config["system_template"] = (
                f"{agent_config['system_template']}\n\n{thread.developer_instructions}"
            )
        environment = get_environment(environment_config, default_type="sandbox")
        hook_roots = [home / "hooks", *(root / "hooks" for root in plugin_roots)]
        if snapshot.project_trusted:
            hook_roots.append(Path(thread.cwd) / ".hekgemi" / "hooks")
        return get_agent(
            get_model(config=model_config),
            environment,
            agent_config,
            default_type="codex",
            hooks=load_hook_manager(environment, *hook_roots),
            approval_handler=lambda call, tool: approvals.request(thread.id, call, tool),
            tools=[
                *builtin_tools(),
                *git_tools(),
                *thread_agent_tools(manager_holder["manager"], thread.id),
                browser_tool(
                    lambda arguments: browser.action(
                        arguments["action"],
                        confirmed=True,
                        **{key: value for key, value in arguments.items() if key not in {"action", "confirmed"}},
                    )
                ),
            ],
        )

    store = ThreadStore(home)
    manager = ThreadManager(store, CodexTurnExecutor(factory, store))
    manager_holder["manager"] = manager
    manager.approvals = approvals
    approvals.manager = manager
    return manager


@app.command("app-server")
def app_server(
    home: Path = typer.Option(None, "--home", help="HekGemi state directory."),
    profile: str = typer.Option("", "--profile"),
    transport: str = typer.Option("stdio", "--transport", help="stdio, unix or websocket."),
    socket_path: Path = typer.Option(None, "--socket"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
    bearer_token: str = typer.Option("", "--bearer-token", envvar="HEKGEMI_APP_SERVER_TOKEN"),
) -> None:
    """Serve the shared JSON-RPC app-server."""
    resolved_home = home or default_home()
    server = AppServer(configured_manager(resolved_home, Path.cwd(), profile=profile))
    if transport == "stdio":
        server.serve_stdio()
    elif transport == "unix":
        server.serve_unix(socket_path or resolved_home / "app-server.sock")
    elif transport == "websocket":
        asyncio.run(server.serve_websocket(host, port, bearer_token=bearer_token))
    else:
        raise typer.BadParameter("transport must be stdio, unix or websocket")


@app.command()
def tui(
    cwd: Path = typer.Option(Path.cwd(), "--cwd"),
    thread_id: str = typer.Option("", "--thread"),
    profile: str = typer.Option("", "--profile"),
    home: Path = typer.Option(None, "--home"),
) -> None:
    """Open the interactive terminal client on the shared runtime protocol."""
    resolved_home = home or default_home()
    from minisweagent.tui import StdioRpcClient

    HekGemiTui(StdioRpcClient(resolved_home, cwd, profile), cwd, thread_id).run()


@app.command("exec")
def execute(
    task: str = typer.Argument(..., help="Task for the coding agent."),
    cwd: Path = typer.Option(Path.cwd(), "--cwd"),
    thread_id: str = typer.Option("", "--thread", help="Continue an existing thread."),
    model: str = typer.Option("", "--model"),
    profile: str = typer.Option("", "--profile"),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    home: Path = typer.Option(None, "--home"),
    permissions: str = typer.Option("workspace-write", "--permissions"),
    yes: bool = typer.Option(False, "--yes", help="Confirm danger-full-access."),
) -> None:
    """Execute one turn and persist it in a reusable thread."""
    resolved_home = home or default_home()
    manager = configured_manager(
        resolved_home, cwd, model_name=model, profile=profile, interactive_approvals=True
    )
    if permissions == "danger-full-access" and not yes:
        raise typer.BadParameter("danger-full-access requires --yes")
    if permissions not in {"read-only", "workspace-write", "danger-full-access"}:
        raise typer.BadParameter("unknown permission profile")
    thread = (
        manager.store.get_thread(thread_id)
        if thread_id
        else manager.create_thread(cwd, model=model, permission_profile=permissions)
    )
    turn = manager.start_turn(thread.id, task, background=False)
    result = {"thread": thread.to_dict(), "turn": turn.to_dict()}
    console.print_json(data=result) if json_output else console.print(turn.final_output or turn.error)
    if turn.status.value not in {"completed", "limited"}:
        raise typer.Exit(1)


@app.command("resume")
def resume_thread(
    thread_id: str,
    task: str,
    profile: str = typer.Option("", "--profile"),
    json_output: bool = typer.Option(False, "--json"),
    home: Path = typer.Option(None, "--home"),
) -> None:
    """Continue an existing thread with one new turn."""
    resolved_home = home or default_home()
    store = ThreadStore(resolved_home)
    thread = store.get_thread(thread_id)
    store.close()
    manager = configured_manager(
        resolved_home, Path(thread.cwd), profile=profile, interactive_approvals=True
    )
    turn = manager.start_turn(thread.id, task, background=False)
    result = {"thread": manager.store.get_thread(thread.id).to_dict(), "turn": turn.to_dict()}
    console.print_json(data=result) if json_output else console.print(turn.final_output or turn.error)
    if turn.status.value not in {"completed", "limited"}:
        raise typer.Exit(1)


@app.command("trust")
def trust_workspace(
    cwd: Path = typer.Argument(Path.cwd()),
    revoke: bool = typer.Option(False, "--revoke"),
    home: Path = typer.Option(None, "--home"),
) -> None:
    """Allow or revoke loading of a workspace's project configuration."""
    set_workspace_trust(home or default_home(), cwd, trusted=not revoke)
    console.print(f"{'Revoked' if revoke else 'Trusted'} {cwd.resolve()}")


@app.command("thread-start")
def thread_start(
    cwd: Path = typer.Argument(Path.cwd()),
    name: str = typer.Option("", help="Thread display name."),
    home: Path = typer.Option(None, "--home"),
    permissions: str = typer.Option("workspace-write", "--permissions"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    if permissions == "danger-full-access" and not yes:
        raise typer.BadParameter("danger-full-access requires --yes")
    manager = ThreadManager(ThreadStore(home or default_home()))
    console.print_json(data=manager.create_thread(cwd, name=name, permission_profile=permissions).to_dict())


@app.command("thread-list")
def thread_list(
    archived: bool = typer.Option(False, help="List archived threads."),
    home: Path = typer.Option(None, "--home"),
) -> None:
    manager = ThreadManager(ThreadStore(home or default_home()))
    table = Table("ID", "Status", "Name", "Directory", "Updated")
    for thread in manager.store.list_threads(archived=archived):
        table.add_row(thread.id, thread.status.value, thread.name, thread.cwd, f"{thread.updated_at:.0f}")
    console.print(table)


@app.command("thread-show")
def thread_show(thread_id: str, home: Path = typer.Option(None, "--home")) -> None:
    manager = ThreadManager(ThreadStore(home or default_home()))
    console.print_json(data=manager.read_thread(thread_id, include_turns=True, include_items=True))


@app.command("thread-fork")
def thread_fork(thread_id: str, home: Path = typer.Option(None, "--home")) -> None:
    manager = ThreadManager(ThreadStore(home or default_home()))
    console.print_json(data=manager.fork(thread_id).to_dict())


@app.command("fork")
def fork_thread(thread_id: str, home: Path = typer.Option(None, "--home")) -> None:
    """Fork a thread from its completed item history."""
    thread_fork(thread_id, home)


@app.command("thread-archive")
def thread_archive(thread_id: str, home: Path = typer.Option(None, "--home")) -> None:
    manager = ThreadManager(ThreadStore(home or default_home()))
    console.print_json(data=manager.archive(thread_id).to_dict())


@app.command("archive")
def archive_thread(thread_id: str, home: Path = typer.Option(None, "--home")) -> None:
    """Archive an idle thread."""
    thread_archive(thread_id, home)


@app.command()
def review(
    thread_id: str,
    target: str = typer.Option("working-tree", "--target"),
    revision: str = typer.Option("", "--revision"),
    home: Path = typer.Option(None, "--home"),
) -> None:
    """Run an independent read-only reviewer and print its structured result."""
    resolved_home = home or default_home()
    store = ThreadStore(resolved_home)
    thread = store.get_thread(thread_id)
    store.close()
    manager = configured_manager(resolved_home, Path(thread.cwd))
    review_target = {
        "working-tree": {"type": "uncommittedChanges"},
        "commit": {"type": "commit", "sha": revision},
        "base": {"type": "baseBranch", "branch": revision},
    }.get(target)
    if review_target is None:
        raise typer.BadParameter("target must be working-tree, commit, or base")
    _, review_thread_id = manager.start_review(thread_id, review_target, "detached")
    console.print_json(data=manager.wait_agent(review_thread_id))


@app.command()
def doctor(home: Path = typer.Option(None, "--home")) -> None:
    result = run_doctor(home or default_home(), Path.cwd())
    console.print_json(data=result)
    if not result["ok"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
