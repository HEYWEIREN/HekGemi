"""Stable run metrics for milestone and regression comparisons."""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class RunMetrics:
    success: bool
    cost: float
    model_calls: int
    tool_calls: int
    tool_errors: int

    @property
    def tool_error_rate(self) -> float:
        return self.tool_errors / self.tool_calls if self.tool_calls else 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"tool_error_rate": self.tool_error_rate}


def trajectory_metrics(trajectory: dict[str, Any]) -> RunMetrics:
    messages = trajectory.get("messages", [])
    actions = [action for message in messages for action in message.get("extra", {}).get("actions", [])]
    results = [message for message in messages if "returncode" in message.get("extra", {})]
    info = trajectory.get("info", {})
    stats = info.get("model_stats", {})
    return RunMetrics(
        success=info.get("exit_status") in {"Completed", "Submitted"},
        cost=float(stats.get("instance_cost", 0)),
        model_calls=int(stats.get("api_calls", 0)),
        tool_calls=len(actions),
        tool_errors=sum(message["extra"]["returncode"] != 0 for message in results),
    )
