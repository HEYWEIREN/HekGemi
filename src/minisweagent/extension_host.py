"""Local Skills, Plugins and MCP lifecycle used by the app server."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from minisweagent.codex_extensions import load_plugin, load_skills
from minisweagent.hekgemi_config import trusted_workspaces
from minisweagent.mcp import HttpMCPClient, StdioMCPClient


class ExtensionHost:
    def __init__(self, home: Path):
        self.home = home
        self.home.mkdir(parents=True, exist_ok=True)
        self._mcp_clients: dict[str, StdioMCPClient | HttpMCPClient] = {}
        self._mcp_errors: dict[str, str] = {}

    @property
    def mcp_config_path(self) -> Path:
        return self.home / "mcp-servers.json"

    def skills(self, cwd: Path | None = None) -> list[dict[str, str]]:
        roots = [self.home / "skills"]
        if cwd and cwd.resolve() in trusted_workspaces(self.home):
            roots += [cwd / ".agents" / "skills", cwd / ".hekgemi" / "skills"]
        for plugin in self.plugins():
            roots.append(Path(plugin["root"]) / "skills")
        return [skill.metadata() for skill in load_skills(*roots)]

    def read_skill(self, name: str, cwd: Path | None = None) -> dict[str, str]:
        skill = next((item for item in self.skills(cwd) if item["name"] == name), None)
        if skill is None:
            raise KeyError(name)
        return skill | {"instructions": Path(skill["path"]).read_text(encoding="utf-8")}

    def plugins(self) -> list[dict[str, Any]]:
        root = self.home / "plugins"
        if not root.is_dir():
            return []
        plugins = []
        for path in sorted(root.iterdir()):
            try:
                bundle = load_plugin(path)
            except ValueError:
                continue
            plugins.append(
                {
                    "name": bundle.manifest.get("name", path.name),
                    "root": str(path),
                    "manifest": bundle.manifest,
                    "skills": [skill.metadata() for skill in bundle.skills],
                }
            )
        return plugins

    def hooks(self, cwd: Path | None = None) -> list[dict[str, Any]]:
        roots = [self.home / "hooks"]
        if cwd and cwd.resolve() in trusted_workspaces(self.home):
            roots += [cwd / ".hekgemi" / "hooks"]
        hooks = []
        for root in roots:
            if not root.is_dir():
                continue
            for path in sorted(root.glob("*.json")):
                hooks.append({"path": str(path), **json.loads(path.read_text(encoding="utf-8"))})
        return hooks

    def install_plugin(self, source: str | Path) -> dict[str, Any]:
        source_text = str(source)
        if source_text.startswith(("https://", "ssh://", "git@")):
            with tempfile.TemporaryDirectory() as directory:
                subprocess.run(
                    ["git", "clone", "--depth", "1", source_text, directory],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                return self.install_plugin(Path(directory))
        source = Path(source).resolve()
        bundle = load_plugin(source)
        name = str(bundle.manifest.get("name") or source.name)
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
            raise ValueError("Plugin name must be filesystem-safe")
        destination = self.home / "plugins" / name
        if destination.exists():
            raise ValueError(f"Plugin is already installed: {name}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination)
        for server_name, config in bundle.manifest.get("mcpServers", {}).items():
            self.configure_mcp(f"{name}:{server_name}", config)
        return next(plugin for plugin in self.plugins() if plugin["root"] == str(destination))

    def uninstall_plugin(self, name: str) -> None:
        plugin = next((item for item in self.plugins() if item["name"] == name), None)
        if plugin is None:
            raise KeyError(name)
        root = Path(plugin["root"]).resolve()
        plugins_root = (self.home / "plugins").resolve()
        if root.parent != plugins_root:
            raise ValueError("Refusing to remove a plugin outside HEKGEMI_HOME")
        shutil.rmtree(root)

    def _mcp_config(self) -> dict[str, dict[str, Any]]:
        if not self.mcp_config_path.is_file():
            return {}
        value = json.loads(self.mcp_config_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("MCP configuration must be an object")
        return value

    def configure_mcp(self, name: str, config: dict[str, Any]) -> None:
        if not config.get("command") and not config.get("url"):
            raise ValueError("MCP server requires command or url")
        if any(key.lower() in {"token", "bearertoken", "authorization"} for key in config):
            raise ValueError("Store MCP credentials in an environment variable and use bearerTokenEnv")
        servers = self._mcp_config()
        servers[name] = config
        self.mcp_config_path.write_text(json.dumps(servers, indent=2) + "\n", encoding="utf-8")
        self.disconnect_mcp(name)

    def remove_mcp(self, name: str) -> None:
        servers = self._mcp_config()
        if name not in servers:
            raise KeyError(name)
        self.disconnect_mcp(name)
        del servers[name]
        self.mcp_config_path.write_text(json.dumps(servers, indent=2) + "\n", encoding="utf-8")

    def _mcp(self, name: str):
        if name in self._mcp_clients:
            return self._mcp_clients[name]
        config = self._mcp_config().get(name)
        if config is None:
            raise KeyError(name)
        try:
            if config.get("command"):
                client = StdioMCPClient([str(value) for value in config["command"]])
            else:
                token = os.getenv(str(config.get("bearerTokenEnv", "")), "")
                client = HttpMCPClient(str(config["url"]), bearer_token=token)
        except Exception as error:
            self._mcp_errors[name] = str(error) or type(error).__name__
            raise
        self._mcp_clients[name] = client
        self._mcp_errors.pop(name, None)
        return client

    def mcp_status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "transport": "stdio" if config.get("command") else "streamable-http",
                "status": "connected" if name in self._mcp_clients else "error" if name in self._mcp_errors else "stopped",
                "error": self._mcp_errors.get(name, ""),
            }
            for name, config in self._mcp_config().items()
        ]

    def list_mcp_tools(self, name: str) -> list[dict[str, Any]]:
        return self._mcp(name).list_tools()

    def list_mcp_resources(self, name: str) -> list[dict[str, Any]]:
        return self._mcp(name).list_resources()

    def read_mcp_resource(self, name: str, uri: str) -> dict[str, Any]:
        return self._mcp(name).read_resource(uri)

    def list_mcp_prompts(self, name: str) -> list[dict[str, Any]]:
        return self._mcp(name).list_prompts()

    def get_mcp_prompt(self, name: str, prompt: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._mcp(name).get_prompt(prompt, arguments)

    def call_mcp_tool(self, name: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._mcp(name).call_tool(tool, arguments)

    def disconnect_mcp(self, name: str) -> None:
        if client := self._mcp_clients.pop(name, None):
            client.close()

    def close(self) -> None:
        for name in list(self._mcp_clients):
            self.disconnect_mcp(name)
