"""Non-blocking, freshness-first speech inference queue.

Completed audio phrases are not a durable work queue: a caption delayed by 30
seconds is worse than an explicitly dropped phrase during live streaming.
"""
from __future__ import annotations

from dataclasses import dataclass
import queue
import threading
import time
from typing import Callable, Any


@dataclass(frozen=True)
class SpeechJob:
    index: int
    audio: Any
    queued_at: float


class FreshSpeechQueue:
    """Single producer / single worker, bounded backlog, never blocks shutdown.

    When full, discard the OLDEST *waiting* phrase; ongoing inference cannot be
    interrupted. When a waiting phrase ages past max_age_seconds, skip it.
    """

    def __init__(self, max_pending: int = 2, max_age_seconds: float = 6.0,
                 clock: Callable[[], float] = time.monotonic):
        if max_pending < 1:
            raise ValueError("max_pending must be >= 1")
        if max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be > 0")
        self._items: queue.Queue[SpeechJob] = queue.Queue(maxsize=max_pending)
        self._stop = threading.Event()
        self._clock = clock
        self.max_age_seconds = max_age_seconds
        self.submitted = 0
        self.accepted = 0
        self.overflow_drops = 0
        self.stale_drops = 0
        self.shutdown_drops = 0
        self.completed = 0

    @property
    def pending(self) -> int:
        return self._items.qsize()

    @property
    def capacity(self) -> int:
        return self._items.maxsize

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def offer(self, index: int, audio: Any) -> bool:
        """Submit from capture thread; drop old work rather than block audio."""
        if self.stopped:
            return False
        self.submitted += 1
        job = SpeechJob(index, audio, self._clock())
        try:
            self._items.put_nowait(job)
        except queue.Full:
            try:
                self._items.get_nowait()
            except queue.Empty:
                pass  # worker may have removed the old entry concurrently
            else:
                self._items.task_done()
                self.overflow_drops += 1
            try:
                self._items.put_nowait(job)
            except queue.Full:
                # Another producer could have raced us. Remain non-blocking.
                self.overflow_drops += 1
                return False
        self.accepted += 1
        return True

    def next_fresh(self, timeout: float = 0.2) -> SpeechJob | None:
        """Get a fresh phrase or None on timeout/shutdown; task_done is caller's."""
        while not self.stopped:
            try:
                job = self._items.get(timeout=timeout)
            except queue.Empty:
                return None
            if self.stopped or self._clock() - job.queued_at > self.max_age_seconds:
                if not self.stopped:
                    self.stale_drops += 1
                else:
                    self.shutdown_drops += 1
                self._items.task_done()
                continue
            return job
        return None

    def task_done(self) -> None:
        self.completed += 1
        self._items.task_done()

    def stop(self) -> None:
        """Signal worker to exit and clear pending work, without enqueueing sentinel.

        A sentinel via `put(None)` could wait forever when inference crashed and
        the bounded queue was full. An Event + timed get avoids that deadlock.
        """
        self._stop.set()
        while True:
            try:
                self._items.get_nowait()
            except queue.Empty:
                break
            else:
                self._items.task_done()
                self.shutdown_drops += 1

    def snapshot(self) -> dict[str, int]:
        return {
            "pending": self.pending,
            "capacity": self.capacity,
            "submitted": self.submitted,
            "accepted": self.accepted,
            "completed": self.completed,
            "overflow_drops": self.overflow_drops,
            "stale_drops": self.stale_drops,
            "shutdown_drops": self.shutdown_drops,
        }
