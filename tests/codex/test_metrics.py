from minisweagent.metrics import trajectory_metrics


def test_trajectory_metrics_supports_legacy_and_codex_actions() -> None:
    metrics = trajectory_metrics(
        {
            "info": {"exit_status": "Completed", "model_stats": {"instance_cost": 1.5, "api_calls": 2}},
            "messages": [
                {"extra": {"actions": [{"command": "true"}, {"tool_name": "read_file"}]}},
                {"extra": {"returncode": 0}},
                {"extra": {"returncode": 1}},
            ],
        }
    )
    assert metrics.to_dict() == {
        "success": True,
        "cost": 1.5,
        "model_calls": 2,
        "tool_calls": 2,
        "tool_errors": 1,
        "tool_error_rate": 0.5,
    }
    assert trajectory_metrics({"info": {"exit_status": "Submitted"}}).success
