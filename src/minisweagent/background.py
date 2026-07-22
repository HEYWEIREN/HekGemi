"""UI-independent background task and notification contracts."""

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4


class NotificationSink(Protocol):
    def __call__(self, title: str, data: dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class BackgroundTask:
    id: str
    future: Future


class BackgroundTaskManager:
    def __init__(self, notification_sink: NotificationSink | None = None, max_workers: int = 4):
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="hekgemi-task")
        self.notification_sink = notification_sink
        self.tasks: dict[str, BackgroundTask] = {}

    def submit(self, runner: Callable[..., Any], *args, **kwargs) -> str:
        task_id = uuid4().hex
        future = self.executor.submit(runner, *args, **kwargs)
        self.tasks[task_id] = BackgroundTask(task_id, future)
        future.add_done_callback(lambda completed: self._notify(task_id, completed))
        return task_id

    def schedule(self, delay_seconds: float, runner: Callable[..., Any], *args, **kwargs) -> threading.Timer:
        timer = threading.Timer(delay_seconds, self.submit, args=(runner, *args), kwargs=kwargs)
        timer.daemon = True
        timer.start()
        return timer

    def _notify(self, task_id: str, future: Future) -> None:
        if self.notification_sink:
            self.notification_sink(
                "Task completed" if future.exception() is None else "Task failed",
                {"task_id": task_id, "error": str(future.exception() or "")},
            )
