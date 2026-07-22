import json
from pathlib import Path

from typer.testing import CliRunner

from minisweagent.codex_input import user_input_text
from minisweagent.run.hekgemi import app


def test_exec_resume_and_thread_show_share_canonical_runtime(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text(
        """
[model]
model_class = "minisweagent.models.test_models.DeterministicResponseAPIToolcallModel"
model_name = "deterministic"
cost_per_call = 0
outputs = [
  { object = "response", output = [{ type = "message", id = "final", role = "assistant", content = [{ type = "output_text", text = "done" }] }], extra = { actions = [], cost = 0 } }
]

[agent]
cost_limit = 0

[environment]
environment_class = "local"
""".strip()
        + "\n",
        encoding="utf-8",
    )
    runner = CliRunner()
    first = runner.invoke(
        app,
        ["exec", "first", "--cwd", str(tmp_path), "--home", str(home), "--json"],
    )
    assert first.exit_code == 0
    first_result = json.loads(first.stdout)
    assert first_result["turn"]["status"] == "completed"
    assert first_result["turn"]["final_output"] == "done"

    thread_id = first_result["thread"]["id"]
    second = runner.invoke(app, ["resume", thread_id, "second", "--home", str(home), "--json"])
    assert second.exit_code == 0
    second_turn = json.loads(second.stdout)["turn"]
    assert (second_turn["status"], second_turn["final_output"]) == ("completed", "done")

    shown = runner.invoke(app, ["thread-show", thread_id, "--home", str(home)])
    assert shown.exit_code == 0
    history = json.loads(shown.stdout)
    assert [turn["status"] for turn in history["turns"]] == ["completed", "completed"]
    assert [user_input_text(item["content"]) for item in history["items"] if item["type"] == "user_message"] == [
        "first",
        "second",
    ]
