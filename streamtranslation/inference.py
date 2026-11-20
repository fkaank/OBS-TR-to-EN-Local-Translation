"""Supervised inference loop. Can be tested with fake AI backends (no CUDA)."""
from __future__ import annotations

import queue
import sys
import time
import traceback
import threading

from .backpressure import FreshSpeechQueue


class InferenceProgress:
    """Thread-safe record of the phrase currently using the ASR/MT backends."""

    def __init__(self):
        self._lock = threading.Lock()
        self._index = None
        self._started = None

    def begin(self, index: int) -> None:
        with self._lock:
            self._index = index
            self._started = time.monotonic()

    def end(self) -> None:
        with self._lock:
            self._index = None
            self._started = None

    def current(self) -> tuple[int, float] | None:
        with self._lock:
            if self._started is None:
                return None
            return self._index, max(0.0, time.monotonic() - self._started)


def run_inference_worker(jobs: FreshSpeechQueue, recognizer, translator, output,
                         sample_rate: int, fatal_errors: queue.Queue[str],
                         max_consecutive_errors: int = 3,
                         progress: InferenceProgress | None = None) -> None:
    failures = 0
    while not jobs.stopped:
        job = jobs.next_fresh(timeout=0.2)
        if job is None:
            continue
        if progress is not None:
            progress.begin(job.index)
        try:
            t0 = time.monotonic()
            turkish = recognizer.transcribe(job.audio)
            if not turkish:
                print(f"[{job.index}] No speech recognized.", flush=True)
                failures = 0
                continue
            english = translator.translate(turkish)
            if not english:
                print(f"[{job.index}] Empty English translation.", flush=True)
                failures = 0
                continue
            output.write(job.index, turkish, english,
                         round(len(job.audio) / sample_rate, 3),
                         time.monotonic() - t0,
                         time.monotonic() - job.queued_at)
            failures = 0
        except Exception:
            failures += 1
            details = traceback.format_exc()
            print(f"WARNING: inference failed on phrase {job.index} "
                  f"({failures}/{max_consecutive_errors} consecutive):\n{details}",
                  file=sys.stderr, flush=True)
            if failures >= max_consecutive_errors:
                fatal_errors.put_nowait(
                    f"Inference failed {failures} consecutive times. "
                    "Stopped instead of silently freezing. Last error:\n" + details)
                return
        finally:
            if progress is not None:
                progress.end()
            jobs.task_done()
