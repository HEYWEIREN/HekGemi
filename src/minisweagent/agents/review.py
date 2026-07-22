"""Read-only Codex review agent and finding parser."""

import json
from pathlib import Path
from typing import Literal

from minisweagent.agents.codex import CodexAgent, CodexAgentConfig
from minisweagent.git_tools import ReviewFinding


class ReviewAgentConfig(CodexAgentConfig):
    plan_mode: bool = True
    review_target: Literal["working-tree", "commit", "base"] = "working-tree"
    revision: str = ""


class ReviewAgent(CodexAgent):
    def __init__(self, *args, config_class=ReviewAgentConfig, **kwargs):
        super().__init__(*args, config_class=config_class, **kwargs)

    def run(self, task: str = "", **kwargs) -> dict:
        target = self.config.review_target
        revision = self.config.revision
        scope = {
            "working-tree": "Review all uncommitted changes relative to HEAD.",
            "commit": f"Review commit {revision}.",
            "base": f"Review changes relative to {revision}.",
        }[target]
        return super().run(f"{scope}\n{task}", **kwargs)


def parse_findings(path: Path) -> list[ReviewFinding]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [ReviewFinding(**finding) for finding in data]
