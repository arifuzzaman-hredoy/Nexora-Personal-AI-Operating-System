"""In-process cancellation registry for streaming runs (single-worker design)."""

from __future__ import annotations

import asyncio
import uuid


class ActiveRuns:
    def __init__(self) -> None:
        self._events: dict[uuid.UUID, asyncio.Event] = {}

    def register(self, run_id: uuid.UUID) -> asyncio.Event:
        event = asyncio.Event()
        self._events[run_id] = event
        return event

    def unregister(self, run_id: uuid.UUID) -> None:
        self._events.pop(run_id, None)

    def cancel(self, run_id: uuid.UUID) -> bool:
        event = self._events.get(run_id)
        if event is None:
            return False
        event.set()
        return True


active_runs = ActiveRuns()
