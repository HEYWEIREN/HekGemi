import threading
import time
from pathlib import Path

from minisweagent.app_server import AppServer
from minisweagent.codex_policy import ApprovalBroker
from minisweagent.codex_tools import builtin_tools
from minisweagent.codex_types import ToolCall
from minisweagent.runtime import ThreadManager, ThreadStore, TurnKind, TurnStatus
from minisweagent.runtime.manager import TurnOutcome


def test_turn_steer_rejections_are_invalid_request_errors(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "review", kind=TurnKind.REVIEW)
    server = AppServer(manager)

    for request_id, expected_turn_id, message in (
        (1, "", "expectedTurnId must not be empty"),
        (2, "stale", "expected active turn id `stale`"),
        (3, turn.id, "cannot steer a review turn"),
    ):
        response = server.handle(
            {
                "id": request_id,
                "method": "turn/steer",
                "params": {
                    "threadId": thread.id,
                    "expectedTurnId": expected_turn_id,
                    "input": [{"type": "text", "text": "direction"}],
                },
            }
        )
        assert response and response["error"]["code"] == -32602
        assert message in response["error"]["message"]


def test_turn_steer_forwards_optional_context_and_client_id(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "work")

    response = AppServer(manager).handle(
        {
            "id": 1,
            "method": "turn/steer",
            "params": {
                "threadId": thread.id,
                "expectedTurnId": turn.id,
                "input": [{"type": "text", "text": "direction"}],
                "clientUserMessageId": "client-steer",
                "responsesapiClientMetadata": {"fiber_run_id": "fiber-steer"},
                "additionalContext": {
                    "automation_info": {"value": "run two", "kind": "application"}
                },
            },
        }
    )

    assert response and response["result"] == {"turnId": turn.id}
    item = next(
        event.data["item"]
        for event in manager.store.events(thread.id, turn_id=turn.id)
        if event.data.get("item", {}).get("steer")
    )
    assert item["clientId"] == "client-steer"
    assert manager.store.get_thread(thread.id).additional_context["automation_info"]["value"] == "run two"


def test_review_start_defaults_to_an_inline_review_turn(tmp_path: Path) -> None:
    release = threading.Event()

    def executor(thread, turn, user_input, emit, cancelled):
        release.wait(2)
        return TurnOutcome("reviewed")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), executor)
    thread = manager.create_thread(tmp_path)
    response = AppServer(manager).handle(
        {
            "id": 1,
            "method": "review/start",
            "params": {"threadId": thread.id, "target": {"type": "uncommittedChanges"}},
        }
    )
    assert response and response["result"]["reviewThreadId"] == thread.id
    assert response["result"]["turn"]["status"] == "inProgress"
    turn = manager.store.get_turn(response["result"]["turn"]["id"])
    assert turn.thread_id == thread.id and turn.kind == TurnKind.REVIEW
    release.set()
    assert manager.wait_turn(turn.id, 2).status == TurnStatus.COMPLETED


def test_turn_start_persists_sticky_context_and_snapshots_it(tmp_path: Path) -> None:
    cwd = tmp_path / "nested"
    cwd.mkdir()
    home = tmp_path / "state"
    manager = ThreadManager(ThreadStore(home))
    thread = manager.create_thread(tmp_path)
    server = AppServer(manager)
    response = server.handle(
        {
            "id": 1,
            "method": "turn/start",
            "params": {
                "threadId": thread.id,
                "input": [{"type": "text", "text": "work"}],
                "cwd": str(cwd),
                "model": "gpt-test",
                "permissions": "read-only",
                "approvalPolicy": "never",
                "effort": "high",
                "summary": "detailed",
                "serviceTier": "fast",
                "personality": "pragmatic",
                "runtimeWorkspaceRoots": [str(cwd)],
                "approvalsReviewer": "user",
                "collaborationMode": {
                    "mode": "plan",
                    "settings": {
                        "model": "gpt-collab",
                        "reasoning_effort": "low",
                        "developer_instructions": "Only produce a plan.",
                    },
                },
                "clientUserMessageId": None,
                "responsesapiClientMetadata": None,
                "additionalContext": None,
                "environments": None,
                "outputSchema": None,
                "multiAgentMode": None,
            },
        }
    )
    assert response and "result" in response
    turn = manager.store.get_turn(response["result"]["turn"]["id"])
    assert turn.context == {
        "cwd": str(cwd),
        "model": "gpt-collab",
        "permissionProfile": "read-only",
        "approvalPolicy": "never",
        "networkAccess": False,
        "effort": "low",
        "summary": "detailed",
        "serviceTier": "fast",
        "personality": "pragmatic",
        "collaborationMode": "plan",
        "developerInstructions": "Only produce a plan.",
        "additionalContext": {},
    }
    manager.interrupt_turn(thread.id, turn.id)
    manager.store.close()

    manager = ThreadManager(ThreadStore(home))
    restored = manager.store.get_thread(thread.id)
    assert (restored.cwd, restored.model, restored.permission_profile) == (
        str(cwd),
        "gpt-collab",
        "read-only",
    )
    assert restored.collaboration_mode == "plan"
    inherited = manager.store.start_turn(thread.id, "next")
    assert inherited.context == turn.context


def test_turn_start_rejects_unsupported_or_conflicting_sandbox_context(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    server = AppServer(manager)

    for request_id, extra, message in (
        (
            1,
            {"permissions": "read-only", "sandboxPolicy": {"type": "readOnly"}},
            "cannot be combined",
        ),
        (2, {"sandboxPolicy": {"type": "externalSandbox"}}, "not supported"),
        (3, {"sandboxPolicy": {"type": "dangerFullAccess"}}, "requires thread/permissions/set"),
        (4, {"environments": [{"id": "remote"}]}, "Unsupported turn context: environments"),
        (
            5,
            {"responsesapiClientMetadata": {"turn_id": "spoofed"}},
            "Reserved responsesapiClientMetadata: turn_id",
        ),
    ):
        response = server.handle(
            {
                "id": request_id,
                "method": "turn/start",
                "params": {
                    "threadId": thread.id,
                    "input": [{"type": "text", "text": "work"}],
                    **extra,
                },
            }
        )
        assert response and response["error"]["code"] == -32602
        assert message in response["error"]["message"]
    assert manager.store.turns(thread.id) == []


def test_approval_is_connection_scoped_server_request_and_response(tmp_path: Path) -> None:
    decisions = []
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "run")
    server = AppServer(manager, lambda *values: decisions.append(values))
    connection = server.connect()
    messages = []
    unsubscribe = connection.subscribe(messages.append)
    connection.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    connection.handle({"method": "initialized", "params": {}})

    manager.store.append_event(
        "item/tool_started",
        thread.id,
        {"itemId": "command-item", "callId": "call-1", "name": "shell"},
        turn_id=turn.id,
    )
    manager.store.append_event(
        "approval/required",
        thread.id,
        {"id": "approval-1", "callId": "call-1", "tool": "shell", "commands": ["git push"]},
        turn_id=turn.id,
    )

    request = messages[-1]
    assert request == {
        "id": "approval:approval-1",
        "method": "item/commandExecution/requestApproval",
        "params": {
            "threadId": thread.id,
            "turnId": turn.id,
            "itemId": "command-item",
            "startedAtMs": request["params"]["startedAtMs"],
            "approvalId": "approval-1",
            "environmentId": None,
            "reason": None,
            "command": "git push",
            "cwd": str(tmp_path),
            "commandActions": [],
            "availableDecisions": ["accept", "acceptForSession", "decline", "cancel"],
        },
    }
    connection.handle({"id": request["id"], "result": {"decision": "acceptForSession"}})
    assert decisions == [(thread.id, "approval-1", "approve", "", "thread")]
    unsubscribe()


def test_disconnecting_approval_client_rejects_pending_request(tmp_path: Path) -> None:
    decisions = []
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "change")
    server = AppServer(manager, lambda *values: decisions.append(values))
    connection = server.connect()
    unsubscribe = connection.subscribe(lambda message: None)
    connection.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    connection.handle({"method": "initialized", "params": {}})
    manager.store.append_event(
        "approval/required",
        thread.id,
        {"id": "approval-2", "callId": "call-2", "tool": "apply_patch"},
        turn_id=turn.id,
    )

    unsubscribe()
    assert decisions == [
        (thread.id, "approval-2", "reject", "Approval client disconnected", "once")
    ]


def test_malformed_approval_response_is_declined(tmp_path: Path) -> None:
    decisions = []
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "run")
    server = AppServer(manager, lambda *values: decisions.append(values))
    connection = server.connect()
    messages = []
    connection.subscribe(messages.append)
    connection.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    connection.handle({"method": "initialized", "params": {}})
    manager.store.append_event(
        "approval/required",
        thread.id,
        {"id": "approval-3", "callId": "call-3", "tool": "shell", "commands": ["git push"]},
        turn_id=turn.id,
    )

    connection.handle(
        {"id": messages[-1]["id"], "result": {"decision": "accept", "scope": "thread"}}
    )
    assert decisions == [(thread.id, "approval-3", "reject", "", "once")]


def test_cancel_approval_response_interrupts_turn(tmp_path: Path) -> None:
    decisions = []
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "run")
    server = AppServer(manager, lambda *values: decisions.append(values))
    connection = server.connect()
    messages = []
    connection.subscribe(messages.append)
    connection.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    connection.handle({"method": "initialized", "params": {}})
    manager.store.append_event(
        "approval/required",
        thread.id,
        {"id": "approval-4", "callId": "call-4", "tool": "apply_patch"},
        turn_id=turn.id,
    )

    connection.handle({"id": messages[-1]["id"], "result": {"decision": "cancel"}})
    assert decisions == [(thread.id, "approval-4", "reject", "", "once")]
    assert manager.store.get_turn(turn.id).status == TurnStatus.INTERRUPTED


def test_pending_broker_approval_is_delivered_when_client_subscribes(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    broker = ApprovalBroker()
    broker.manager = manager
    manager.approvals = broker
    thread = manager.create_thread(tmp_path)
    manager.store.start_turn(thread.id, "run")
    connection = AppServer(manager).connect()
    connection.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    connection.handle({"method": "initialized", "params": {}})
    grants = []
    tool = next(item for item in builtin_tools() if item.name == "shell")
    worker = threading.Thread(
        target=lambda: grants.append(
            broker.request(thread.id, ToolCall("call-5", "shell", {"command": "git push"}), tool)
        )
    )
    worker.start()
    deadline = time.monotonic() + 2
    while not broker.pending() and time.monotonic() < deadline:
        time.sleep(0.01)
    messages = []

    connection.subscribe(messages.append)
    connection.handle({"id": messages[-1]["id"], "result": {"decision": "accept"}})
    worker.join(2)

    assert not worker.is_alive()
    assert len(grants) == 1 and grants[0].approved and grants[0].scope == "once"
    assert [message["method"] for message in messages] == [
        "item/commandExecution/requestApproval"
    ]
