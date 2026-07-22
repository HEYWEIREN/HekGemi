import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from minisweagent.runtime.protocol_v2 import (
    PROTOCOL_VERSION,
    InitializedParams,
    InitializeParams,
    ThreadForkParams,
    TurnSteerParams,
    validate_client_notification_params,
    validate_rpc_params,
    validate_rpc_result,
    validate_server_notification_params,
    validate_server_request_params,
    validate_server_request_result,
)


def test_protocol_types_are_generated_from_v2_manifest() -> None:
    root = Path(__file__).resolve().parents[2]
    subprocess.run([sys.executable, "scripts/generate_protocol_types.py", "--check"], cwd=root, check=True)
    assert PROTOCOL_VERSION == "2.0"


def test_internal_approval_events_are_not_server_notifications() -> None:
    manifest = json.loads((Path(__file__).resolve().parents[2] / "protocol/v2.json").read_text())
    approvals = {"approval/required", "approval/resolved"}

    assert approvals <= set(manifest["notifications"])
    assert approvals.isdisjoint(manifest["serverNotifications"])


def test_protocol_manifest_matches_app_server_methods() -> None:
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root / "src/minisweagent/app_server.py").read_text())
    methods = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare) or not isinstance(node.left, ast.Name) or node.left.id != "method":
            continue
        for comparator in node.comparators:
            values = comparator.elts if isinstance(comparator, (ast.Set, ast.Tuple, ast.List)) else [comparator]
            methods.update(value.value for value in values if isinstance(value, ast.Constant) and isinstance(value.value, str))
    assert methods == set(json.loads((root / "protocol/v2.json").read_text())["requests"])


def test_generated_protocol_preserves_required_and_optional_params() -> None:
    assert ThreadForkParams.__required_keys__ == frozenset({"threadId"})
    assert ThreadForkParams.__optional_keys__ == frozenset({"lastTurnId", "beforeTurnId"})
    assert TurnSteerParams.__optional_keys__ == frozenset(
        {"clientUserMessageId", "responsesapiClientMetadata", "additionalContext"}
    )
    with pytest.raises(ValueError, match="missing required params: threadId"):
        validate_rpc_params("thread/fork", {})
    with pytest.raises(ValueError, match="param 'threadId' must be string"):
        validate_rpc_params("thread/read", {"threadId": 7})
    with pytest.raises(ValueError, match="missing required params: capabilities, clientInfo"):
        validate_rpc_params("initialize", {})
    with pytest.raises(ValueError, match="param 'clientInfo' must be ClientInfo"):
        validate_rpc_params(
            "initialize",
            {"clientInfo": {"name": "tui", "title": None}, "capabilities": None},
        )
    with pytest.raises(ValueError, match=r"param 'input' must be UserInput\[\]"):
        validate_rpc_params("turn/start", {"threadId": "thread", "input": [{"text": "missing type"}]})
    with pytest.raises(ValueError, match=r"param 'input' must be UserInput\[\]"):
        validate_rpc_params("turn/start", {"threadId": "thread", "input": [{"type": "image"}]})
    validate_rpc_params(
        "turn/start",
        {
            "threadId": "thread",
            "input": [{"type": "text", "text": "work"}],
            "approvalPolicy": "on-request",
            "sandboxPolicy": {
                "type": "workspaceWrite",
                "writableRoots": ["/workspace"],
                "networkAccess": False,
            },
            "effort": "ultra",
            "summary": "concise",
            "personality": "friendly",
            "runtimeWorkspaceRoots": ["/workspace"],
            "approvalsReviewer": "user",
            "additionalContext": {
                "browser_info": {"value": "tab one", "kind": "untrusted"}
            },
            "collaborationMode": {
                "mode": "plan",
                "settings": {
                    "model": "gpt-test",
                    "reasoning_effort": "high",
                    "developer_instructions": None,
                },
            },
            "outputSchema": None,
        },
    )
    with pytest.raises(ValueError, match="param 'additionalContext' must be AdditionalContext"):
        validate_rpc_params(
            "turn/start",
            {
                "threadId": "thread",
                "input": [{"type": "text", "text": "work"}],
                "additionalContext": {"browser_info": {"value": "tab", "kind": "trusted"}},
            },
        )
    with pytest.raises(ValueError, match="missing required params: expectedTurnId"):
        validate_rpc_params(
            "turn/steer",
            {"threadId": "thread", "input": [{"type": "text", "text": "direction"}]},
        )
    validate_rpc_params(
        "turn/steer",
        {
            "threadId": "thread",
            "expectedTurnId": "turn",
            "input": [{"type": "text", "text": "direction"}],
            "clientUserMessageId": "client-2",
            "responsesapiClientMetadata": {"fiber_run_id": "fiber-steer"},
            "additionalContext": {
                "automation_info": {"value": "run two", "kind": "application"}
            },
        },
    )
    validate_rpc_params("turn/interrupt", {"threadId": "thread", "turnId": "turn"})
    with pytest.raises(ValueError, match="missing required params: turnId"):
        validate_rpc_params("turn/interrupt", {"threadId": "thread"})
    validate_rpc_result("turn/interrupt", {})
    with pytest.raises(ValueError, match="TurnInterruptResponse"):
        validate_rpc_result("turn/interrupt", {"turn": {}})
    validate_rpc_params("thread/compact/start", {"threadId": "thread"})
    with pytest.raises(ValueError, match="unknown params: summary"):
        validate_rpc_params(
            "thread/compact/start", {"threadId": "thread", "summary": "client supplied"}
        )
    validate_rpc_params(
        "review/start",
        {"threadId": "thread", "target": {"type": "baseBranch", "branch": "main"}},
    )
    with pytest.raises(ValueError, match="param 'target' must be ReviewTarget"):
        validate_rpc_params("review/start", {"threadId": "thread", "target": "working-tree"})
    validate_rpc_params("browser/action", {"action": "open", "url": "https://example.com"})

    validate_rpc_result("thread/list", {"data": []})
    with pytest.raises(ValueError, match="result for 'thread/list' must be ThreadListResponse"):
        validate_rpc_result("thread/list", {"threads": []})

    assert InitializeParams.__required_keys__ == frozenset({"clientInfo", "capabilities"})
    assert InitializedParams.__required_keys__ == frozenset()
    validate_client_notification_params("initialized", {})
    with pytest.raises(ValueError, match="unknown client notification"):
        validate_client_notification_params("unknown", {})
    validate_server_notification_params(
        "item/agentMessage/delta",
        {"threadId": "thread", "turnId": "turn", "itemId": "item", "delta": "hello"},
    )
    with pytest.raises(ValueError, match="unknown params: data, seq"):
        validate_server_notification_params(
            "item/agentMessage/delta",
            {"threadId": "thread", "turnId": "turn", "itemId": "item", "delta": "hello", "seq": 1, "data": {}},
        )
    validate_server_request_params(
        "item/fileChange/requestApproval",
        {"threadId": "thread", "turnId": "turn", "itemId": "item", "startedAtMs": 1},
    )
    validate_server_request_result(
        "item/fileChange/requestApproval", {"decision": "accept"}
    )
    with pytest.raises(ValueError, match="FileChangeRequestApprovalResponse"):
        validate_server_request_result(
            "item/fileChange/requestApproval", {"decision": "approve"}
        )


def test_generated_json_schema_exposes_versioned_request_union() -> None:
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "protocol/generated/v2.schema.json").read_text())

    assert schema["$id"].endswith("/v2.schema.json")
    assert len(schema["$defs"]["UserInput"]["oneOf"]) == 7
    assert len(schema["$defs"]["ClientRequest"]["oneOf"]) == len(
        json.loads((root / "protocol/v2.json").read_text())["requests"]
    )
    assert schema["$defs"]["ThreadForkParams"]["required"] == ["threadId"]
    assert schema["$defs"]["ClientNotification"]["oneOf"] == [
        {"$ref": "#/$defs/InitializedNotification"}
    ]
    assert len(schema["$defs"]["ThreadItem"]["oneOf"]) == 7
    assert len(schema["$defs"]["ServerNotification"]["oneOf"]) == len(
        json.loads((root / "protocol/v2.json").read_text())["serverNotifications"]
    )
    assert len(schema["$defs"]["ServerRequest"]["oneOf"]) == len(
        json.loads((root / "protocol/v2.json").read_text())["serverRequests"]
    )


def test_static_event_producers_are_declared_in_protocol() -> None:
    root = Path(__file__).resolve().parents[2]
    events = set()
    for path in (root / "src/minisweagent").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if (
                name in {"emit", "append_event"}
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and "/" in node.args[0].value
            ):
                events.add(node.args[0].value)
    assert events <= set(json.loads((root / "protocol/v2.json").read_text())["notifications"])
