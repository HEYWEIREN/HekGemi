from minisweagent.multiagent import AgentPool, multiagent_tools


def test_agent_pool_returns_role_summary_and_tool_schemas() -> None:
    pool = AgentPool(max_workers=1)
    task_id = pool.spawn(lambda task: {"summary": task.upper()}, "inspect", "explorer")
    assert pool.wait(task_id) == {"summary": "INSPECT"}
    assert pool.summary(task_id) | {"id": "stable"} == {
        "id": "stable",
        "role": "explorer",
        "worktree": "",
        "done": True,
        "cancelled": False,
        "result": {"summary": "INSPECT"},
        "error": "",
    }
    assert [tool.name for tool in multiagent_tools(pool, lambda task: task)] == [
        "spawn_agent",
        "wait_agent",
        "interrupt_agent",
    ]
