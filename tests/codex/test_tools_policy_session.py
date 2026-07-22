from pathlib import Path

from minisweagent.codex_policy import PermissionPolicy
from minisweagent.codex_tools import FunctionTool, ToolContext, ToolRegistry, object_schema
from minisweagent.codex_types import ToolCall
from minisweagent.environments.local import LocalEnvironment
from minisweagent.session import SessionStore


def _context(tmp_path: Path) -> ToolContext:
    return ToolContext(LocalEnvironment(cwd=str(tmp_path)), tmp_path)


def test_registry_returns_structured_unknown_and_validation_errors(tmp_path: Path) -> None:
    tool = FunctionTool(
        "echo",
        "echo",
        object_schema({"text": {"type": "string"}}, ["text"]),
        "read",
        lambda arguments, context: arguments["text"],
    )
    registry = ToolRegistry([tool])
    assert registry.execute(ToolCall("1", "missing", {}), _context(tmp_path)).is_error
    invalid = registry.execute(ToolCall("2", "echo", {"extra": True}), _context(tmp_path))
    assert invalid.is_error and invalid.metadata["error_type"] == "ValueError"
    assert registry.execute(ToolCall("3", "echo", {"text": "ok"}), _context(tmp_path)).output == "ok"


def test_function_schema_is_strict_only_when_every_property_is_required() -> None:
    required = FunctionTool(
        "required",
        "required",
        object_schema({"text": {"type": "string"}}, ["text"]),
        "read",
        lambda arguments, context: "",
    )
    optional = FunctionTool(
        "optional",
        "optional",
        object_schema({"text": {"type": "string"}}, []),
        "read",
        lambda arguments, context: "",
    )
    assert required.schema()["strict"] is True
    assert optional.schema()["strict"] is False


def test_plan_mode_denies_writes_and_rules_can_deny_network() -> None:
    write = FunctionTool("write", "write", object_schema({}, []), "write", lambda arguments, context: "")
    shell = FunctionTool(
        "shell",
        "shell",
        object_schema({"command": {"type": "string"}}, ["command"]),
        "execute",
        lambda arguments, context: "",
    )
    call = ToolCall("1", "write", {})
    assert PermissionPolicy(plan_mode=True).decide(call, write) == "deny"
    network_call = ToolCall("2", "shell", {"command": "curl https://example.com"})
    assert PermissionPolicy(rules={"network": "deny"}).decide(network_call, shell) == "deny"


def test_session_checkpoint_resume_and_compaction(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    store.append("model_response", {"id": "r1"})
    store.checkpoint([{"role": "user", "content": "x"}], cost=1.25, n_calls=2)
    store.compact("summary", 2)
    assert store.resume() == {"messages": [{"role": "user", "content": "x"}], "cost": 1.25, "n_calls": 2}
    assert [event.type for event in store.events()] == ["model_response", "checkpoint", "compaction"]
