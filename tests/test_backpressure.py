"""Overload / failure regression tests. Run without CUDA or model downloads."""
import queue
import threading
import time
import unittest
from unittest.mock import Mock

import numpy as np

from streamtranslation.audio import Microphone
from streamtranslation.backpressure import FreshSpeechQueue
from streamtranslation.inference import run_inference_worker, InferenceProgress
from streamtranslation.main import parse_args


class QueueTests(unittest.TestCase):
    def test_overflow_replaces_oldest_instead_of_freezing(self):
        tick = [0.]
        jobs = FreshSpeechQueue(max_pending=2, max_age_seconds=10., clock=lambda: tick[0])
        for i in range(1, 51):
            self.assertTrue(jobs.offer(i, np.zeros(1600)))
        self.assertEqual(jobs.overflow_drops, 48)
        self.assertEqual(jobs.pending, 2)
        self.assertEqual(jobs.next_fresh().index, 49)
        jobs.task_done()
        self.assertEqual(jobs.next_fresh().index, 50)
        jobs.task_done()
        self.assertEqual(jobs.pending, 0)
        jobs.stop()

    def test_stale_waiting_phrases_are_skipped(self):
        tick = [0.]
        jobs = FreshSpeechQueue(max_pending=2, max_age_seconds=5., clock=lambda: tick[0])
        jobs.offer(1, np.zeros(5))
        tick[0] = 6.
        jobs.offer(2, np.zeros(5))
        self.assertEqual(jobs.next_fresh(timeout=0.001).index, 2)
        jobs.task_done()
        self.assertEqual(jobs.stale_drops, 1)
        jobs.stop()

    def test_stop_on_full_queue_returns_immediately(self):
        jobs = FreshSpeechQueue(max_pending=1)
        jobs.offer(1, np.zeros(5))
        t0 = time.monotonic()
        jobs.stop()
        self.assertLess(time.monotonic() - t0, .2)
        self.assertEqual(jobs.pending, 0)
        self.assertEqual(jobs.shutdown_drops, 1)
        self.assertFalse(jobs.offer(2, np.zeros(5)))

    def test_bounded_worker_exit_on_shutdown(self):
        jobs = FreshSpeechQueue(max_pending=1)
        errors = queue.Queue()
        worker = threading.Thread(target=run_inference_worker,
                                  args=(jobs, Mock(), Mock(), Mock(), 16000, errors),
                                  daemon=True)
        worker.start()
        jobs.stop()
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())

    def test_one_inference_exception_does_not_kill_worker(self):
        jobs = FreshSpeechQueue(max_pending=2)
        recognizer = Mock()
        recognizer.transcribe.side_effect = [RuntimeError('GPU transient'), 'Merhaba']
        translator = Mock()
        translator.translate.return_value = 'Hello'
        output = Mock()
        errors = queue.Queue()
        worker = threading.Thread(target=run_inference_worker,
                                  args=(jobs, recognizer, translator, output, 16000, errors, 3),
                                  daemon=True)
        worker.start()
        jobs.offer(1, np.zeros(1600))
        deadline = time.monotonic() + 2
        while jobs.completed < 1 and time.monotonic() < deadline:
            time.sleep(.005)
        jobs.offer(2, np.zeros(1600))
        deadline = time.monotonic() + 2
        while jobs.completed < 2 and time.monotonic() < deadline:
            time.sleep(.005)
        jobs.stop()
        worker.join(timeout=1)
        self.assertEqual(output.write.call_count, 1)
        self.assertTrue(errors.empty())
        self.assertFalse(worker.is_alive())

    def test_three_consecutive_errors_report_fatal_without_deadlock(self):
        jobs = FreshSpeechQueue(max_pending=2)
        recognizer = Mock()
        recognizer.transcribe.side_effect = RuntimeError('simulated permanent GPU error')
        errors = queue.Queue(maxsize=1)
        worker = threading.Thread(target=run_inference_worker,
                                  args=(jobs, recognizer, Mock(), Mock(), 16000, errors, 3),
                                  daemon=True)
        worker.start()
        for i in range(3):
            jobs.offer(i + 1, np.zeros(1600))
            deadline = time.monotonic() + 2
            while jobs.completed < i + 1 and time.monotonic() < deadline:
                time.sleep(.005)
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertIn('3 consecutive', errors.get_nowait())
        # Mimic main's finally while the dead worker cannot drain pending work.
        jobs.offer(9, np.zeros(1600))
        jobs.offer(10, np.zeros(1600))
        t0 = time.monotonic()
        jobs.stop()
        self.assertLess(time.monotonic() - t0, .2)

    def test_watchdog_tracks_current_inference_and_clears(self):
        progress = InferenceProgress()
        self.assertIsNone(progress.current())
        progress.begin(17)
        index, seconds = progress.current()
        self.assertEqual(index, 17)
        self.assertGreaterEqual(seconds, 0)
        progress.end()
        self.assertIsNone(progress.current())

    def test_cmd_args(self):
        args = parse_args(['--queue-size', '4', '--max-queue-age-sec', '3',
                           '--max-consecutive-errors', '2'])
        self.assertEqual((args.queue_size, args.max_queue_age_sec,
                          args.max_consecutive_errors), (4, 3., 2))

    def test_audio_callback_keeps_newest_when_capture_queue_is_full(self):
        # Create an object without initializing sounddevice; invoke only callback.
        mic = object.__new__(Microphone)
        mic.blocks = queue.Queue(maxsize=2)
        mic.input_status = None
        mic.dropped_blocks = 0
        for i in range(3):
            mic._callback(np.full((512, 1), i, dtype=np.float32), 512, None, None)
        self.assertEqual(mic.dropped_blocks, 1)
        self.assertEqual(float(mic.blocks.get_nowait()[0]), 1.)
        self.assertEqual(float(mic.blocks.get_nowait()[0]), 2.)


if __name__ == '__main__':
    unittest.main()
