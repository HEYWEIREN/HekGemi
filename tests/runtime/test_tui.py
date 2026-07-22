import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from minisweagent.app_server import AppServer
from minisweagent.codex_input import user_input_text
from minisweagent.runtime import ThreadManager, ThreadStore, ViewItem
from minisweagent.runtime.manager import TurnOutcome
from minisweagent.tui import (
    ApprovalCell,
    ApprovalScreen,
    BacktrackScreen,
    CommandCell,
    CompactionCell,
    ConfirmScreen,
    DetailScreen,
    FileChangeCell,
    HekGemiTui,
    ReasoningCell,
    ReviewFindingCell,
    StdioRpcClient,
    ThreadPickerScreen,
    TranscriptItem,
    _cell_type,
    _format_elapsed,
    _tool_body,
)


@pytest.mark.asyncio
async def test_model_command_handles_store_notification_on_ui_thread(tmp_path: Path) -> None:
    server = AppServer(ThreadManager(ThreadStore(tmp_path / "state")))
    app = HekGemiTui(server, tmp_path)

    async with app.run_test():
        app._command("/model gpt-5.5")
        await app.workers.wait_for_complete()
        assert server.manager.store.get_thread(app.thread_id).model == "gpt-5.5"


@pytest.mark.asyncio
async def test_submit_renders_only_the_canonical_user_item(tmp_path: Path) -> None:
    server = AppServer(ThreadManager(ThreadStore(tmp_path / "state")))
    app = HekGemiTui(server, tmp_path)

    async with app.run_test():
        composer = app.query_one("#composer")
        composer.text = "hello"
        app.action_submit()
        await app.workers.wait_for_complete()

        assert [
            user_input_text(item.content)
            for item in app.state.visible_items()
            if item.type == "user_message"
        ] == ["hello"]
        assert len([item for item in app._item_widgets.values() if item.item_id in app.state.item_order]) == 1


@pytest.mark.asyncio
async def test_enter_submits_and_ctrl_j_inserts_newline(tmp_path: Path) -> None:
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome(f"reply: {user_input_text(user_input)}"),
    )
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.focus()
        await pilot.press("a", "ctrl+j", "b")
        assert composer.text == "a\nb"
        assert manager.store.turns(thread.id) == []

        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert [turn.final_output for turn in manager.store.turns(thread.id)] == ["reply: a\nb"]
        assert composer.text == ""


@pytest.mark.asyncio
async def test_attached_image_is_structured_input_and_survives_history(tmp_path: Path) -> None:
    captured = []

    def executor(thread, turn, user_input, emit, cancelled):
        captured.append(user_input)
        return TurnOutcome("seen")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), executor)
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)
    image = tmp_path / "clipboard.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        app._attach_image(image)
        composer.text = f"describe {composer.text}"
        app.action_submit()
        await app.workers.wait_for_complete()
        manager.wait_turn(manager.store.turns(thread.id)[0].id, 2)
        await pilot.pause()

        assert captured == [
            [
                {"type": "localImage", "path": str(image)},
                {
                    "type": "text",
                    "text": "describe [Image #1]",
                    "text_elements": [
                        {
                            "byteRange": {"start": 9, "end": 19},
                            "placeholder": "[Image #1]",
                        }
                    ],
                },
            ]
        ]

        composer.focus()
        await pilot.press("up")
        assert composer.text == "describe [Image #1]"
        assert [(attachment.path, attachment.placeholder) for attachment in app._draft_images] == [
            (image, "[Image #1]")
        ]

    resumed = HekGemiTui(AppServer(manager), tmp_path, thread.id)
    async with resumed.run_test() as pilot:
        composer = resumed.query_one("#composer")
        composer.focus()
        await pilot.press("up")
        assert composer.text == "describe [Image #1]"
        assert [(attachment.path, attachment.placeholder) for attachment in resumed._draft_images] == [
            (image, "[Image #1]")
        ]


@pytest.mark.asyncio
async def test_composer_history_restores_persisted_prompts(tmp_path: Path) -> None:
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome(f"reply: {user_input_text(user_input)}"),
    )
    thread = manager.create_thread(tmp_path)
    manager.start_turn(thread.id, "first", background=False)
    manager.start_turn(thread.id, "second", background=False)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.focus()
        await pilot.press("up")
        assert composer.text == "second"
        await pilot.press("up")
        assert composer.text == "first"
        await pilot.press("down")
        assert composer.text == "second"
        await pilot.press("down")
        assert composer.text == ""


@pytest.mark.asyncio
async def test_ctrl_c_requires_confirmation_to_quit_when_idle(tmp_path: Path) -> None:
    app = HekGemiTui(AppServer(ThreadManager(ThreadStore(tmp_path / "state"))), tmp_path)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+c")
        assert "Ctrl+C again to quit" in str(app.query_one("#command-hint").render())
        assert app._quit_primed is True

        await pilot.press("x")
        assert app._quit_primed is False


@pytest.mark.asyncio
async def test_bang_command_persists_user_shell_without_creating_turn(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.text = "!printf shell-output"
        app.action_submit()
        await app.workers.wait_for_complete()
        for _ in range(20):
            await pilot.pause(0.05)
            items = [item for item in app.state.visible_items() if item.type == "user_shell"]
            if items and items[0].status == "completed":
                break

        assert manager.store.turns(thread.id) == []
        assert [(item.content, item.output, item.status) for item in items] == [
            ("printf shell-output", "shell-output", "completed")
        ]
        assert [
            event.type for event in manager.store.events(thread.id) if event.data.get("item", {}).get("type") == "user_shell"
        ] == ["item/started", "item/completed"]

    assert [
        (item["content"], item["output"])
        for item in manager.read_thread(thread.id, include_items=True)["items"]
        if item["type"] == "user_shell"
    ] == [("printf shell-output", "shell-output")]


@pytest.mark.asyncio
async def test_bang_command_records_nonzero_exit_as_failed_item(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.text = "!sh -c 'printf shell-failure; exit 7'"
        app.action_submit()
        await app.workers.wait_for_complete()
        for _ in range(20):
            await pilot.pause(0.05)
            items = [item for item in app.state.visible_items() if item.type == "user_shell"]
            if items and items[0].status == "failed":
                break

        assert manager.store.turns(thread.id) == []
        assert [(item.output, item.status, item.isError, item.metadata["returncode"]) for item in items] == [
            ("shell-failure", "failed", True, 7)
        ]


@pytest.mark.asyncio
async def test_active_item_moves_to_history_when_completed(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        manager.store.append_event(
            "item/started",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "in_progress"}},
        )
        await pilot.pause()
        assert app._item_widgets["answer"].parent.id == "active-cell"
        assert app.query_one("#active-cell").display

        manager.store.append_event(
            "item/completed",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "completed", "content": "done"}},
        )
        await pilot.pause()
        assert app._item_widgets["answer"].parent.id == "transcript"
        assert not app.query_one("#active-cell").display


@pytest.mark.asyncio
async def test_submit_steers_follow_ups_into_the_active_turn(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    class Executor:
        def __init__(self) -> None:
            self.steers = []

        def __call__(self, thread, turn, user_input, emit, cancelled):
            started.set()
            release.wait(2)
            return TurnOutcome(f"reply: {user_input_text(user_input)}")

        def steer(self, thread_id, user_input):
            self.steers.append((thread_id, user_input_text(user_input)))

    executor = Executor()
    manager = ThreadManager(ThreadStore(tmp_path / "state"), executor)
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.text = "initial"
        app.action_submit()
        await app.workers.wait_for_complete()
        assert started.wait(1)

        composer.text = "follow one"
        app.action_submit()
        composer.text = "follow two"
        app.action_submit()
        for _ in range(3):
            await pilot.pause()
            await app.workers.wait_for_complete()

        assert len(manager.store.turns(thread.id)) == 1
        assert executor.steers == [(thread.id, "follow one"), (thread.id, "follow two")]
        assert not app._queued_inputs[thread.id]
        assert [
            user_input_text(event.data["item"]["content"])
            for event in manager.store.events(thread.id)
            if event.data.get("item", {}).get("steer")
        ] == ["follow one", "follow two"]

        release.set()
        manager.wait_turn(manager.store.turns(thread.id)[0].id, 2)
        for _ in range(4):
            await pilot.pause()
            await app.workers.wait_for_complete()

        assert [turn.final_output for turn in manager.store.turns(thread.id)] == ["reply: initial"]
        assert not app._queued_inputs[thread.id]
        assert not app.query_one("#pending-inputs").display


@pytest.mark.asyncio
async def test_double_escape_forks_before_selected_turn_and_restores_prompt(tmp_path: Path) -> None:
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome(f"reply: {user_input_text(user_input)}"),
    )
    source = manager.create_thread(tmp_path)
    manager.start_turn(source.id, "first", background=False)
    manager.start_turn(source.id, "second", background=False)
    app = HekGemiTui(AppServer(manager), tmp_path, source.id)

    async with app.run_test() as pilot:
        app.action_backtrack()
        assert app.query_one("#command-hint").display
        app.action_backtrack()
        assert isinstance(app.screen, BacktrackScreen)
        assert app.screen.choices[0][1] == "second"

        app.screen.dismiss(app.screen.choices[0])
        await pilot.pause()
        await app.workers.wait_for_complete()

        assert app.thread_id != source.id
        assert manager.store.get_thread(app.thread_id).forked_from_id == source.id
        assert [turn.final_output for turn in manager.store.turns(app.thread_id)] == ["reply: first"]
        assert app.query_one("#composer").text == "second"
        assert len(manager.store.turns(source.id)) == 2


@pytest.mark.asyncio
async def test_fork_replays_raw_checkpoint_as_plain_text(tmp_path: Path) -> None:
    payload = (
        r"\\[link=\\n assert a=b`. Instead, just do `assert func() == b`\\n5. "
        r"The first argument to `pytest.mark.parametrize` should be a tuple\\n"
        r"<IMPORTANT>Do **NOT** add compatibility logic.</IMPORTANT>"
    )
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome("done"),
    )
    source = manager.create_thread(tmp_path)
    turn = manager.start_turn(source.id, "fork me", background=False)
    manager.store.append_event("agent/checkpoint", source.id, {"state": payload}, turn_id=turn.id)
    app = HekGemiTui(AppServer(manager), tmp_path, source.id)

    async with app.run_test() as pilot:
        app.raw_mode = True
        app._render_all()
        app._command("/fork")
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert app.thread_id != source.id
        checkpoint = next(item for item in app.state.visible_items(raw=True) if item.type == "checkpoint")
        assert app._item_widgets[checkpoint.id].render().plain == f"checkpoint\n{checkpoint.content}"
        assert all("Expected markup value" not in widget.render().plain for widget in app._item_widgets.values())


def test_stdio_rpc_client_uses_a_real_app_server_process(tmp_path: Path) -> None:
    client = StdioRpcClient(tmp_path / "state", tmp_path)
    try:
        assert client.process.pid != os.getpid()
        assert client.server_info["protocolVersion"] == "2.0"
        assert client.server_info["platformOs"]
        thread = client.call("thread/start", cwd=str(tmp_path))["thread"]
        assert client.call("thread/read", threadId=thread["id"])["thread"]["id"] == thread["id"]
    finally:
        client.close()


def test_stdio_rpc_client_reports_process_exit_without_rpc_timeout(tmp_path: Path) -> None:
    client = StdioRpcClient(tmp_path / "state", tmp_path)
    client.process.terminate()
    client.process.wait(5)
    try:
        with pytest.raises(RuntimeError, match="App server exited with code"):
            client.call("thread/list")
    finally:
        client.close()


def test_stdio_app_server_survives_non_object_json(tmp_path: Path) -> None:
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "minisweagent.run.hekgemi",
            "app-server",
            "--transport",
            "stdio",
            "--home",
            str(tmp_path / "state"),
        ],
        cwd=tmp_path,
        env=os.environ | {"MSWEA_SILENT_STARTUP": "1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        assert process.stdin is not None
        assert process.stdout is not None
        process.stdin.write("[]\n")
        process.stdin.flush()
        assert json.loads(process.stdout.readline())["error"]["code"] == -32600

        process.stdin.write(
            '{"id":1,"method":"initialize","params":{"clientInfo":{"name":"test","title":null,'
            '"version":"1"},"capabilities":null}}\n'
        )
        process.stdin.flush()
        response = json.loads(process.stdout.readline())
        assert response["result"]["protocolVersion"] == "2.0"
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(5)


def test_transcript_marks_active_cell_and_folds_failed_attempt() -> None:
    active = TranscriptItem(ViewItem("answer", "assistant_message", status="in_progress"))
    failed = TranscriptItem(
        ViewItem("attempt", "model_attempt", status="rejected", content="first\nsecond\nfull response")
    )
    raw = TranscriptItem(
        ViewItem("attempt-raw", "model_attempt", status="rejected", content="first\nsecond\nfull response"),
        raw=True,
    )

    assert active.has_class("active-cell")
    assert "Ctrl+O to expand" in str(failed.render())
    assert "full response" in str(raw.render())

    tool_failure = TranscriptItem(ViewItem("tool", "tool", status="failed", isError=True))
    assert tool_failure.has_class("state-failed")


def test_tool_body_shows_input_and_folds_long_output() -> None:
    item = ViewItem(
        "tool",
        "tool",
        name="shell",
        output="\n".join(f"line {index}" for index in range(15)),
        metadata={"inputPreview": "$ pytest -q"},
    )

    assert _tool_body(item, raw=False).startswith("$ pytest -q\nline 0")
    assert "5 lines hidden" in _tool_body(item, raw=False)
    assert "Ctrl+O to expand" in _tool_body(item, raw=False)
    assert "line 14" in _tool_body(item, raw=False)
    assert "lines hidden" not in _tool_body(item, raw=True)


def test_elapsed_status_uses_codex_compact_format() -> None:
    assert [_format_elapsed(value) for value in (0, 59, 60, 3599, 3600, 7389)] == [
        "0s",
        "59s",
        "1m 00s",
        "59m 59s",
        "1h 00m 00s",
        "2h 03m 09s",
    ]


def test_tui_keeps_commands_file_changes_and_failures_separate(tmp_path: Path) -> None:
    app = HekGemiTui(AppServer(ThreadManager(ThreadStore(tmp_path / "state"))), tmp_path)
    tools = [
        ViewItem("tool-1", "tool", name="shell", output="passed", metadata={"inputPreview": "$ pytest"}),
        ViewItem(
            "tool-2",
            "tool",
            status="failed",
            name="apply_patch",
            output="conflict",
            isError=True,
            metadata={"inputPreview": "patch app.py"},
        ),
        ViewItem("tool-3", "tool", status="interrupted", name="shell", metadata={"inputPreview": "$ sleep 10"}),
    ]
    app.state.items = {item.id: item for item in tools}
    app.state.item_order = [item.id for item in tools]

    assert [(item.name, item.status, item.isError) for item in app._display_items()] == [
        ("shell", "completed", False),
        ("apply_patch", "failed", True),
        ("shell", "interrupted", False),
    ]

    app.raw_mode = True
    assert app._display_items() == tools


def test_tui_selects_dedicated_cells() -> None:
    assert _cell_type(ViewItem("command", "tool", name="shell")) is CommandCell
    assert _cell_type(ViewItem("patch", "tool", name="apply_patch")) is FileChangeCell
    assert _cell_type(ViewItem("reasoning", "reasoning")) is ReasoningCell
    assert _cell_type(ViewItem("review", "review_finding")) is ReviewFindingCell
    assert _cell_type(ViewItem("approval", "approval")) is ApprovalCell
    assert _cell_type(ViewItem("compaction", "compaction")) is CompactionCell
    assert _cell_type(ViewItem("message", "assistant_message")) is TranscriptItem


def test_transcript_treats_backslashes_and_markup_as_plain_text() -> None:
    payload = r"\\[link=\\n [bold red]AGENTS.md[/] <IMPORTANT>do not parse</IMPORTANT>"

    assert TranscriptItem(ViewItem("raw", "checkpoint", content=payload)).render().plain == f"checkpoint\n{payload}"


def test_tui_coalesces_repeated_reads_as_exploration(tmp_path: Path) -> None:
    app = HekGemiTui(AppServer(ThreadManager(ThreadStore(tmp_path / "state"))), tmp_path)
    tools = [
        ViewItem("read-1", "tool", name="read_file", metadata={"inputPreview": "path=auth.rs"}),
        ViewItem("read-2", "tool", name="read_file", metadata={"inputPreview": "path=shimmer.rs"}),
        ViewItem("read-3", "tool", name="read_file", metadata={"inputPreview": "path=auth.rs"}),
    ]
    app.state.items = {item.id: item for item in tools}
    app.state.item_order = [item.id for item in tools]

    assert [(item.name, item.output) for item in app._display_items()] == [
        ("Explored", "└ Read auth.rs, shimmer.rs")
    ]


@pytest.mark.asyncio
async def test_resume_restores_transcript_and_full_access_requires_confirmation(tmp_path: Path) -> None:
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome(f"reply: {user_input_text(user_input)}"),
    )
    thread = manager.create_thread(tmp_path)
    manager.start_turn(thread.id, "remember this", background=False)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test():
        assert [
            (item.type, user_input_text(item.content) if item.type == "user_message" else item.content)
            for item in app.state.visible_items()
        ] == [
            ("user_message", "remember this"),
            ("assistant_message", "reply: remember this"),
        ]

        app._command("/permissions danger-full-access")
        assert isinstance(app.screen, ConfirmScreen)
        assert manager.store.get_thread(thread.id).permission_profile == "workspace-write"


@pytest.mark.asyncio
async def test_thread_picker_switches_workspaces_and_restores_per_thread_drafts(tmp_path: Path) -> None:
    first_cwd = tmp_path / "first"
    second_cwd = tmp_path / "second"
    first_cwd.mkdir()
    second_cwd.mkdir()
    manager = ThreadManager(
        ThreadStore(tmp_path / "state"),
        lambda thread, turn, user_input, emit, cancelled: TurnOutcome(user_input_text(user_input)),
    )
    first = manager.create_thread(first_cwd, name="alpha")
    second = manager.create_thread(second_cwd, name="beta")
    archived = manager.create_thread(tmp_path, name="old")
    manager.start_turn(first.id, "first transcript", background=False)
    manager.start_turn(second.id, "second transcript", background=False)
    manager.archive(archived.id)
    app = HekGemiTui(AppServer(manager), first_cwd, first.id)

    async with app.run_test() as pilot:
        composer = app.query_one("#composer")
        composer.text = "draft alpha"
        app._pending_turn_starts.add(first.id)
        app._begin_thread_switch(second.id)
        await app.workers.wait_for_complete()

        assert app.thread_id == second.id
        assert app.cwd == second_cwd.resolve()
        assert composer.text == ""
        assert first.id in app._pending_turn_starts
        assert [
            item.content
            for item in app.state.visible_items()
            if item.type == "assistant_message"
        ] == ["second transcript"]

        composer.text = "draft beta"
        app._begin_thread_switch(first.id)
        await app.workers.wait_for_complete()
        assert composer.text == "draft alpha"
        assert [
            item.content
            for item in app.state.visible_items()
            if item.type == "assistant_message"
        ] == ["first transcript"]

        app._command("/threads beta")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, ThreadPickerScreen)
        assert [thread["id"] for thread in app.screen.filtered_threads] == [second.id]
        app.screen.dismiss(None)
        await pilot.pause()

        app._begin_thread_switch(archived.id, unarchive=True)
        await app.workers.wait_for_complete()
        assert app.thread_id == archived.id
        assert manager.store.get_thread(archived.id).archived is False


@pytest.mark.asyncio
async def test_stream_tool_and_approval_events_update_existing_cards(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager, lambda *values: None), tmp_path, thread.id)

    async with app.run_test() as pilot:
        manager.store.append_event(
            "item/started",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "in_progress"}},
        )
        manager.store.append_event(
            "item/delta",
            thread.id,
            {"itemId": "answer", "type": "assistant_message", "field": "content", "delta": "done"},
        )
        manager.store.append_event(
            "item/completed",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "completed", "content": "done"}},
        )
        manager.store.append_event(
            "item/tool_started",
            thread.id,
            {"itemId": "tool", "callId": "call", "name": "shell"},
        )
        manager.store.append_event(
            "item/tool_completed",
            thread.id,
            {"itemId": "tool", "callId": "call", "name": "shell", "status": "completed", "output": "passed"},
        )
        manager.store.append_event("approval/required", thread.id, {"id": "approval", "commands": ["pytest"]})
        await pilot.pause()

        assert app.state.items["answer"].content == "done"
        assert app.state.items["tool"].output == "passed"
        assert list(app._item_widgets).count("answer") == 1
        assert isinstance(app._item_widgets["tool"], CommandCell)
        assert isinstance(app._item_widgets["approval:approval"], ApprovalCell)
        assert app.query_one("#approval-actions").display
        assert app._item_widgets["approval:approval"].parent.id == "active-cell"

        app._approval_decided("accept")
        await pilot.pause()
        assert not app.query_one("#approval-actions").display
        assert app._item_widgets["approval:approval"].parent.id == "transcript"


@pytest.mark.asyncio
async def test_resume_deduplicates_codex_notifications_buffered_during_hydration(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    server = AppServer(manager)
    app = HekGemiTui(server, tmp_path, thread.id)
    messages = []
    server.subscribe(messages.append)

    async with app.run_test() as pilot:
        turn = manager.store.start_turn(thread.id, "hello")
        manager.store.append_event(
            "item/started",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "in_progress"}},
            turn_id=turn.id,
        )
        manager.store.append_event(
            "item/delta",
            thread.id,
            {"itemId": "answer", "type": "assistant_message", "field": "content", "delta": "done"},
            turn_id=turn.id,
        )
        manager.store.append_event(
            "item/completed",
            thread.id,
            {"item": {"id": "answer", "type": "assistant_message", "status": "completed", "content": "done"}},
            turn_id=turn.id,
        )
        await pilot.pause()
        snapshot = server.dispatch("thread/resume", {"threadId": thread.id})
        app._hydrating = True
        for message in messages:
            app._notification(message)
        app._hydrate(snapshot)

        assert app.state.items["answer"].content == "done"
        assert app.state.items["answer"].status == "completed"


@pytest.mark.asyncio
async def test_approval_modal_sends_exact_decline_response(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    decisions = []

    def resolve(thread_id, request_id, decision, comment, scope):
        decisions.append((thread_id, request_id, decision, comment, scope))
        manager.store.append_event(
            "approval/resolved",
            thread_id,
            {"id": request_id, "decision": decision, "comment": comment, "scope": scope},
        )
        return {"id": request_id, "decision": decision, "comment": comment, "scope": scope}

    app = HekGemiTui(AppServer(manager, resolve), tmp_path, thread.id)
    async with app.run_test() as pilot:
        manager.store.append_event(
            "approval/required",
            thread.id,
            {"id": "approval", "tool": "shell", "commands": ["git push origin main"]},
        )
        await pilot.pause()
        await pilot.click("#review-approval")
        assert isinstance(app.screen, ApprovalScreen)
        options = app.screen.query_one("#approval-options")
        options.highlighted = 2
        options.focus()
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert decisions == [(thread.id, "approval", "reject", "", "once")]
        assert app.state.items["approval:approval"].status == "reject"


@pytest.mark.asyncio
async def test_rejected_stream_attempt_replaces_full_card_with_summary(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test() as pilot:
        manager.store.append_event(
            "item/started",
            thread.id,
            {"item": {"id": "failed", "type": "assistant_message", "status": "in_progress"}},
        )
        manager.store.append_event(
            "item/delta",
            thread.id,
            {"itemId": "failed", "type": "assistant_message", "delta": "full failed output"},
        )
        manager.store.append_event(
            "item/completed",
            thread.id,
            {"item": {"id": "failed", "type": "assistant_message", "status": "discarded"}},
        )
        manager.store.append_event(
            "model/call_failed",
            thread.id,
            {"attemptId": "a1", "label": "MODEL ATTEMPT #1 REJECTED", "head": "first", "tail": "last"},
        )
        await pilot.pause()

        assert "failed" not in app._item_widgets
        assert "model-attempt:a1" in app._item_widgets
        assert [(item.type, item.content) for item in app.state.visible_items()] == [
            ("model_attempt", "MODEL ATTEMPT #1 REJECTED\nhead: first\ntail: last")
        ]

        await pilot.press("ctrl+o")
        assert app.raw_mode is True
        assert "failed" in app._item_widgets


@pytest.mark.asyncio
async def test_resume_switches_state_and_status_opens_detail(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    first = manager.create_thread(tmp_path)
    second = manager.create_thread(tmp_path, model="gpt-test")
    app = HekGemiTui(AppServer(manager), tmp_path, first.id)

    async with app.run_test():
        app._command(f"/resume {second.id}")
        await app.workers.wait_for_complete()
        assert app.thread_id == second.id
        assert app.state.thread["model"] == "gpt-test"

        app._command("/status")
        await app.workers.wait_for_complete()
        assert isinstance(app.screen, DetailScreen)
        assert "maturity: beta" in app.screen.body
        assert "MODEL CALLS" in app.screen.body
        assert "resolved: gpt-test" in app.screen.body


@pytest.mark.asyncio
async def test_diff_panel_contains_untracked_files(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "new.txt").write_text("new line\n")
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    app = HekGemiTui(AppServer(manager), tmp_path, thread.id)

    async with app.run_test():
        app._command("/diff")
        await app.workers.wait_for_complete()
        assert isinstance(app.screen, DetailScreen)
        assert "new.txt" in app.screen.body
