"""Small host-side MCP stdio client."""

import json
import subprocess
import threading
from typing import Any
from urllib.request import Request, urlopen

from minisweagent.telemetry import span


class StdioMCPClient:
    def __init__(self, command: list[str], *, protocol_version: str = "2025-06-18"):
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self._lock = threading.Lock()
        self._request_id = 0
        self.request(
            "initialize",
            {
                "protocolVersion": protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "HekGemi", "version": "0.1"},
            },
        )
        self.notify("notifications/initialized", {})

    def _send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> Any:
        with span("hekgemi.mcp", transport="stdio", method=method):
            return self._request(method, params)

    def _request(self, method: str, params: dict[str, Any]) -> Any:
        with self._lock:
            self._request_id += 1
            request_id = self._request_id
            self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
            assert self.process.stdout is not None
            while line := self.process.stdout.readline():
                response = json.loads(line)
                if response.get("id") != request_id:
                    continue
                if "error" in response:
                    raise RuntimeError(response["error"])
                return response.get("result")
        raise RuntimeError("MCP server closed stdout")

    def notify(self, method: str, params: dict[str, Any]) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def list_tools(self) -> list[dict[str, Any]]:
        return self.request("tools/list", {}).get("tools", [])

    def list_resources(self) -> list[dict[str, Any]]:
        return self.request("resources/list", {}).get("resources", [])

    def read_resource(self, uri: str) -> dict[str, Any]:
        return self.request("resources/read", {"uri": uri})

    def list_prompts(self) -> list[dict[str, Any]]:
        return self.request("prompts/list", {}).get("prompts", [])

    def get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("prompts/get", {"name": name, "arguments": arguments})

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        content = result.get("content", [])
        output = "\n".join(item.get("text", "") for item in content if item.get("type") == "text")
        return {"output": output, "is_error": bool(result.get("isError")), "content": content}

    def close(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=5)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


class HttpMCPClient:
    def __init__(self, url: str, *, bearer_token: str = "", protocol_version: str = "2025-06-18"):
        self.url = url
        self.bearer_token = bearer_token
        self._request_id = 0
        self.request(
            "initialize",
            {
                "protocolVersion": protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "HekGemi", "version": "0.1"},
            },
        )

    def request(self, method: str, params: dict[str, Any]) -> Any:
        with span("hekgemi.mcp", transport="streamable-http", method=method):
            return self._request(method, params)

    def _request(self, method: str, params: dict[str, Any]) -> Any:
        self._request_id += 1
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.bearer_token:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": params}
        ).encode()
        with urlopen(Request(self.url, body, headers), timeout=30) as response:
            content_type = response.headers.get("Content-Type", "")
            text = response.read().decode()
        if "text/event-stream" in content_type:
            text = next(
                line.removeprefix("data:").strip()
                for line in text.splitlines()
                if line.startswith("data:") and line.removeprefix("data:").strip() != "[DONE]"
            )
        result = json.loads(text)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result.get("result")

    def list_tools(self) -> list[dict[str, Any]]:
        return self.request("tools/list", {}).get("tools", [])

    def list_resources(self) -> list[dict[str, Any]]:
        return self.request("resources/list", {}).get("resources", [])

    def read_resource(self, uri: str) -> dict[str, Any]:
        return self.request("resources/read", {"uri": uri})

    def list_prompts(self) -> list[dict[str, Any]]:
        return self.request("prompts/list", {}).get("prompts", [])

    def get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("prompts/get", {"name": name, "arguments": arguments})

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        content = result.get("content", [])
        return {
            "output": "\n".join(item.get("text", "") for item in content if item.get("type") == "text"),
            "is_error": bool(result.get("isError")),
            "content": content,
        }

    def close(self) -> None:
        return None
