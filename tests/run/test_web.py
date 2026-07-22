import subprocess
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from minisweagent.codex_input import user_input_text
from minisweagent.run.web import (
    CreateRunRequest,
    DecisionRequest,
    RunManager,
    ThreadRunManager,
    create_api,
    workspace_diff,
)


def _model_config(path: Path, outputs: list[dict]) -> Path:
    path.write_text(
        yaml.safe_dump(
            {
                "model": {
                    "model_class": "minisweagent.models.test_models.DeterministicModel",
                    "model_name": "deterministic",
                    "outputs": outputs,
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def _output(content: str, command: str) -> dict:
    return {"role": "assistant", "content": content, "extra": {"actions": [{"command": command}], "cost": 1}}


def _response_model_config(path: Path, submissions: list[str] | None = None) -> Path:
    submissions = submissions or ["done"]
    path.write_text(
        yaml.safe_dump(
            {
                "model": {
                    "model_class": (
                        "minisweagent.models.test_models.DeterministicResponseAPIToolcallModel"
                    ),
                    "model_name": "deterministic",
                    "cost_per_call": 0,
                    "outputs": [
                        {
                            "object": "response",
                            "output": [
                                {
                                    "id": f"m{index}",
                                    "type": "message",
                                    "role": "assistant",
                                    "content": [{"type": "output_text", "text": submission}],
                                }
                            ],
                            "extra": {"actions": [], "cost": 0},
                        }
                        for index, submission in enumerate(submissions)
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def _request(tmp_path: Path, config_path: Path, mode: str = "confirm") -> CreateRunRequest:
    return CreateRunRequest(task="Test web run", cwd=str(tmp_path), mode=mode, config_specs=[str(config_path)])


def _wait_for(manager: RunManager, run_id: str, predicate, timeout: float = 3) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        summary = next(run for run in manager.list_runs() if run["id"] == run_id)
        if predicate(summary):
            return summary
        time.sleep(0.01)
    raise AssertionError(f"Run {run_id} did not reach the expected state")


def test_run_manager_approve_persists_trajectory_and_events(tmp_path):
    config_path = _model_config(
        tmp_path / "model.yaml",
        [_output("Finish", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")],
    )
    manager = RunManager(tmp_path / "runs")
    run = manager.start(_request(tmp_path, config_path))
    waiting = _wait_for(manager, run["id"], lambda summary: summary["status"] == "waiting_approval")

    manager.decide(run["id"], DecisionRequest(request_id=waiting["approval"]["id"], decision="approve"))
    completed = _wait_for(manager, run["id"], lambda summary: summary["status"] == "completed")
    _wait_for(manager, run["id"], lambda _: manager.is_done(run["id"]))

    assert completed["steps"] == 1
    assert (tmp_path / "runs" / f"{run['id']}.traj.json").is_file()
    assert (tmp_path / "runs" / f"{run['id']}.patch").is_file()
    assert manager.get_run(run["id"])["info"]["web_run"]["status"] == "completed"
    assert {event["type"] for event in manager.events_after(run["id"], 0)} >= {
        "status",
        "message",
        "approval_required",
        "done",
    }


def test_run_manager_rejects_then_recovers(tmp_path):
    config_path = _model_config(
        tmp_path / "model.yaml",
        [
            _output("First", "echo first"),
            _output("Finish", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        ],
    )
    manager = RunManager(tmp_path / "runs")
    run = manager.start(_request(tmp_path, config_path))
    first = _wait_for(manager, run["id"], lambda summary: summary["status"] == "waiting_approval")
    first_id = first["approval"]["id"]

    manager.decide(
        run["id"],
        DecisionRequest(request_id=first_id, decision="reject", comment="Do not run that command"),
    )
    second = _wait_for(
        manager,
        run["id"],
        lambda summary: summary["status"] == "waiting_approval"
        and summary["approval"]
        and summary["approval"]["id"] != first_id,
    )
    manager.decide(run["id"], DecisionRequest(request_id=second["approval"]["id"], decision="approve"))
    _wait_for(manager, run["id"], lambda summary: summary["status"] == "completed")

    messages = manager.get_run(run["id"])["messages"]
    assert any("Do not run that command" in str(message.get("content")) for message in messages)


def test_run_manager_stop_and_single_active_run(tmp_path):
    config_path = _model_config(
        tmp_path / "model.yaml",
        [_output("Wait", "echo waiting")],
    )
    manager = RunManager(tmp_path / "runs")
    run = manager.start(_request(tmp_path, config_path))
    _wait_for(manager, run["id"], lambda summary: summary["status"] == "waiting_approval")

    with pytest.raises(RuntimeError, match="Another run is already active"):
        manager.start(_request(tmp_path, config_path))

    assert manager.stop(run["id"])["status"] == "stopping"
    _wait_for(manager, run["id"], lambda summary: summary["status"] == "cancelled")


def test_run_manager_yolo_and_api_surface(tmp_path):
    config_path = _model_config(
        tmp_path / "model.yaml",
        [_output("Finish", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")],
    )
    manager = RunManager(tmp_path / "runs")
    client = TestClient(create_api(manager))

    assert client.get("/api/config").status_code == 200
    assert "api_key" not in client.get("/api/config").text.lower()
    assert client.post("/api/runs", json={"task": "x", "cwd": str(tmp_path / "missing")}).status_code == 400

    response = client.post(
        "/api/runs",
        json={
            "task": "Test API",
            "cwd": str(tmp_path),
            "mode": "yolo",
            "config_specs": [str(config_path)],
        },
    )
    assert response.status_code == 201
    run_id = response.json()["id"]
    _wait_for(manager, run_id, lambda summary: summary["status"] == "completed")
    _wait_for(manager, run_id, lambda _: manager.is_done(run_id))

    assert client.get("/api/runs").json()[0]["id"] == run_id
    assert client.get(f"/api/runs/{run_id}").json()["info"]["web_run"]["status"] == "completed"
    assert client.get(f"/api/runs/{run_id}/diff").status_code == 200
    stream = client.get(f"/api/runs/{run_id}/events")
    assert stream.status_code == 200
    assert "event: snapshot" in stream.text
    assert client.get("/api/runs/missing").status_code == 404


def test_workspace_diff_handles_git_and_non_git_directories(tmp_path):
    assert workspace_diff(tmp_path)["available"] is False
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("before\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "initial"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    tracked.write_text("after\n", encoding="utf-8")
    (tmp_path / "new.txt").write_text("new\n", encoding="utf-8")

    diff = workspace_diff(tmp_path)

    assert diff["available"] is True
    assert diff["dirty"] is True
    assert {file["path"] for file in diff["files"]} == {"tracked.txt", "new.txt"}
    assert "-before" in diff["patch"]
    assert "+after" in diff["patch"]
    assert "b/new.txt" in diff["patch"]


def test_create_api_serves_a_built_frontend(tmp_path):
    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>mini workbench</h1>", encoding="utf-8")

    response = TestClient(create_api(RunManager(tmp_path / "runs"), frontend)).get("/")

    assert response.status_code == 200
    assert "mini workbench" in response.text


def test_thread_run_manager_uses_canonical_events_and_survives_restart(tmp_path):
    config = _response_model_config(tmp_path / "response.yaml")
    state = tmp_path / "state"
    manager = ThreadRunManager(state)
    request = CreateRunRequest(
        task="canonical web turn",
        cwd=str(tmp_path),
        mode="yolo",
        agent_profile="codex",
        config_specs=[str(config)],
    )

    run = manager.start(request)
    completed = _wait_for(manager, run["id"], lambda summary: summary["status"] == "completed")
    first_client = manager.events_after(run["id"], 0)
    second_client = manager.events_after(run["id"], 0)

    assert completed["steps"] == 1
    assert first_client == second_client
    assert first_client == [event.to_dict() for event in manager.store.events(run["id"])]
    assert {event["type"] for event in first_client} >= {
        "thread/started",
        "turn/started",
        "item/created",
        "agent/checkpoint",
        "turn/completed",
    }
    assert any(
        event["type"] == "item/created" and event["data"].get("item", {}).get("type") == "assistant_message"
        for event in first_client
    )
    manager.store.close()

    restarted = ThreadRunManager(state)
    assert restarted.list_runs()[0]["status"] == "completed"
    assert restarted.get_run(run["id"])["turns"][0]["final_output"] == "done"


def test_thread_run_manager_continues_same_thread_through_web_api(tmp_path):
    config = _response_model_config(tmp_path / "response.yaml", ["first", "second"])
    manager = ThreadRunManager(tmp_path / "state")
    client = TestClient(create_api(manager))
    response = client.post(
        "/api/runs",
        json={
            "task": "first question",
            "cwd": str(tmp_path),
            "mode": "yolo",
            "agent_profile": "codex",
            "config_specs": [str(config)],
        },
    )
    run_id = response.json()["id"]
    _wait_for(manager, run_id, lambda summary: summary["status"] == "completed")

    continued = client.post(f"/api/runs/{run_id}/turns", json={"task": "second question"})
    assert continued.status_code == 201
    _wait_for(
        manager,
        run_id,
        lambda summary: summary["status"] == "completed" and len(manager.store.turns(run_id)) == 2,
    )

    assert [turn.final_output for turn in manager.store.turns(run_id)] == ["first", "second"]
    user_items = [
        event.data["item"]["content"]
        for event in manager.store.events(run_id)
        if event.type == "item/created" and event.data.get("item", {}).get("type") == "user_message"
    ]
    assert [user_input_text(item) for item in user_items] == ["first question", "second question"]
