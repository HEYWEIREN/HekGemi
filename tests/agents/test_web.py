import threading
from pathlib import Path

import yaml

from minisweagent.agents.web import ApprovalGate, WebAgent
from minisweagent.environments.local import LocalEnvironment
from minisweagent.exceptions import FormatError
from minisweagent.models.test_models import DeterministicModel, make_output


def test_web_agent_emits_messages_and_waits_for_approval(tmp_path):
    config = yaml.safe_load(Path("src/minisweagent/config/mini.yaml").read_text(encoding="utf-8"))["agent"]
    gate = ApprovalGate()
    approval_ready = threading.Event()
    events = []

    def event_sink(event_type: str, data: dict) -> None:
        events.append((event_type, data))
        if event_type == "approval_required":
            approval_ready.set()

    agent = WebAgent(
        DeterministicModel(
            outputs=[
                make_output(
                    "Finished",
                    [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"}],
                )
            ]
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        event_sink=event_sink,
        approval_gate=gate,
        run_metadata={"id": "test"},
        **{**config, "cost_limit": 0},
    )
    result = {}
    thread = threading.Thread(target=lambda: result.update(agent.run("Finish the task")))
    thread.start()

    assert approval_ready.wait(2)
    assert gate.pending is not None
    assert gate.decide(gate.pending.id, "approve")
    thread.join(2)

    assert not thread.is_alive()
    assert result["exit_status"] == "Submitted"
    assert [event_type for event_type, _ in events].count("message") == 4
    assert [event_type for event_type, _ in events].count("approval_required") == 1
    assert any(data["content"] == "Finished" for event_type, data in events if event_type == "message")


def test_web_agent_accepts_repeated_final_text_after_command(tmp_path):
    config = yaml.safe_load(Path("src/minisweagent/config/mini.yaml").read_text(encoding="utf-8"))["agent"]
    response = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "Final project summary", "tool_calls": None},
            }
        ]
    }

    class RepeatedTextFinalModel(DeterministicModel):
        def query(self, messages, **kwargs):
            if self.current_index < 0:
                return super().query(messages, **kwargs)
            self.current_index += 1
            raise FormatError(
                {
                    "role": "user",
                    "content": "No tool calls found",
                    "extra": {"interrupt_type": "FormatError", "response": response},
                }
            )

    events = []
    agent = WebAgent(
        RepeatedTextFinalModel(outputs=[make_output("Inspect", [{"command": "echo inspected"}])]),
        LocalEnvironment(cwd=str(tmp_path)),
        event_sink=lambda event_type, data: events.append((event_type, data)),
        approval_gate=ApprovalGate(),
        run_metadata={"id": "test"},
        **{**config, "cost_limit": 0, "mode": "yolo"},
    )

    assert agent.run("Summarize the project") == {
        "exit_status": "Submitted",
        "submission": "Final project summary",
    }
    assert agent.n_calls == 3
    assert agent.messages[-2]["content"] == "Final project summary"
    assert events[-1][1]["content"] == "Final project summary"
