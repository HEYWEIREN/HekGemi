from pathlib import Path

import pytest

from minisweagent.hekgemi_config import load_config, set_workspace_trust


def test_config_layers_project_only_after_explicit_trust(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    (workspace / ".hekgemi").mkdir(parents=True)
    home.mkdir()
    (home / "config.toml").write_text('[agent]\napproval_policy = "always"\n', encoding="utf-8")
    (workspace / ".hekgemi" / "config.toml").write_text('[agent]\nplan_mode = true\n', encoding="utf-8")

    untrusted = load_config(home, workspace, system_path=tmp_path / "missing.toml")
    assert "plan_mode" not in untrusted.data["agent"]
    assert untrusted.project_trusted is False

    set_workspace_trust(home, workspace, trusted=True)
    trusted = load_config(home, workspace, system_path=tmp_path / "missing.toml")
    assert trusted.data["agent"]["approval_policy"] == "always"
    assert trusted.data["agent"]["plan_mode"] is True
    assert trusted.project_trusted is True
    assert trusted.sources[-1] == str(workspace / ".hekgemi" / "config.toml")


def test_project_config_cannot_override_host_security_settings(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    (workspace / ".hekgemi").mkdir(parents=True)
    (workspace / ".hekgemi" / "config.toml").write_text('[auth]\ntoken = "project-secret"\n', encoding="utf-8")
    set_workspace_trust(home, workspace, trusted=True)

    with pytest.raises(ValueError, match="cannot override host settings"):
        load_config(home, workspace, system_path=tmp_path / "missing.toml")


def test_cli_override_has_highest_precedence(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text('[model]\nmodel_name = "configured"\n', encoding="utf-8")

    snapshot = load_config(
        home,
        tmp_path,
        overrides={"model": {"model_name": "command-line"}},
        system_path=tmp_path / "missing.toml",
    )

    assert snapshot.data["model"]["model_name"] == "command-line"
    assert snapshot.sources[-1] == "cli"
