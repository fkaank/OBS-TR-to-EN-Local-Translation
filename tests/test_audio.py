import unittest
import numpy as np

from streamtranslation.audio import BLOCK_SAMPLES, SpeechChunker


class FakeVAD:
    def __init__(self, start, end):
        self.num = 0
        self.start = start
        self.end = end
    def __call__(self, frame):
        self.num += 1
        if self.num == self.start:
            return {"start": 1}
        if self.num == self.end:
            return {"end": 1}
        return None


class SegmentTests(unittest.TestCase):
    def test_vad_collects_utterance(self):
        chunker = SpeechChunker(0.5, 500, 6.0, 0.032, vad=FakeVAD(5, 25))
        frame = np.ones(BLOCK_SAMPLES, dtype=np.float32)
        chunks = [chunker.push(frame) for _ in range(25)]
        found = [c for c in chunks if c is not None]
        self.assertEqual(len(found), 1)
        self.assertGreater(len(found[0]), 20 * BLOCK_SAMPLES)
        self.assertIsNone(chunker.flush())

    def test_max_length_keeps_active_vad_state(self):
        chunker = SpeechChunker(0.5, 500, 0.15, 0.032, vad=FakeVAD(1, 25))
        frame = np.ones(BLOCK_SAMPLES, dtype=np.float32)
        chunks = [chunker.push(frame) for _ in range(25)]
        self.assertGreater(sum(c is not None for c in chunks), 1)
        self.assertFalse(chunker.active)
