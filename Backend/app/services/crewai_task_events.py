"""Scoped adapters from CrewAI lifecycle events to durable task checkpoints."""

from contextvars import ContextVar, Token
from datetime import datetime
from threading import Lock
from typing import Callable

_active_tasks: ContextVar[dict[int, tuple[str, Callable[[str, str, datetime | None], None]]] | None] = ContextVar(
    "grocerybrain_active_tasks", default=None
)
_event_errors: ContextVar[list[Exception] | None] = ContextVar("grocerybrain_event_errors", default=None)
_registration_lock = Lock()
_registered = False


def _register_handlers() -> None:
    global _registered
    if _registered:
        return
    with _registration_lock:
        if _registered:
            return
        from crewai.events.event_bus import crewai_event_bus
        from crewai.events.types.task_events import TaskFailedEvent, TaskStartedEvent

        @crewai_event_bus.on(TaskStartedEvent)
        def on_task_started(source, event) -> None:
            active = _active_tasks.get()
            entry = active.get(id(source)) if active else None
            if entry:
                try:
                    entry[1](entry[0], "running", event.timestamp)
                except Exception as exc:
                    errors = _event_errors.get()
                    if errors is not None:
                        errors.append(exc)

        @crewai_event_bus.on(TaskFailedEvent)
        def on_task_failed(source, event) -> None:
            active = _active_tasks.get()
            entry = active.get(id(source)) if active else None
            if entry:
                try:
                    entry[1](entry[0], "failed", event.timestamp)
                except Exception as exc:
                    errors = _event_errors.get()
                    if errors is not None:
                        errors.append(exc)

        _registered = True


class task_event_scope:
    """Temporarily correlate only this crew's actual task events."""

    def __init__(self, tasks, task_keys: list[str], callback: Callable[[str, str, datetime | None], None]):
        _register_handlers()
        self._mapping = {id(task): (key, callback) for task, key in zip(tasks, task_keys)}
        self._token: Token | None = None
        self._error_token: Token | None = None
        self.errors: list[Exception] = []

    def __enter__(self):
        self._token = _active_tasks.set(self._mapping)
        self._error_token = _event_errors.set(self.errors)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._token is not None:
            _active_tasks.reset(self._token)
        if self._error_token is not None:
            _event_errors.reset(self._error_token)
        if exc is None and self.errors:
            raise RuntimeError("Could not persist a CrewAI task lifecycle event") from None
