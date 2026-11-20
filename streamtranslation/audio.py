"""Microphone capture at 16 kHz and low-latency Silero speech segmentation."""
from __future__ import annotations

from collections import deque
import queue
import numpy as np

SAMPLE_RATE = 16_000
BLOCK_SAMPLES = 512  # 32 ms @ 16 kHz; supported Silero input window


class Microphone:
    def __init__(self, device_id: int | None):
        import sounddevice as sd
        self.sd = sd
        self.device_id = device_id
        self.blocks: queue.Queue[np.ndarray] = queue.Queue(maxsize=256)
        self.dropped_blocks = 0
        self.input_status = None

    def _callback(self, indata, frames, time_info, status):
        if status:
            self.input_status = str(status)
        # Never block the PortAudio real-time audio callback with AI inference.
        frame = indata[:, 0].copy()
        try:
            self.blocks.put_nowait(frame)
        except queue.Full:
            # Old buffered audio is already obsolete for live subtitles.
            # Replace it with the newest frame, without blocking PortAudio.
            try:
                self.blocks.get_nowait()
            except queue.Empty:
                pass
            else:
                self.dropped_blocks += 1
            try:
                self.blocks.put_nowait(frame)
            except queue.Full:
                self.dropped_blocks += 1

    def stream(self):
        try:
            self.sd.check_input_settings(device=self.device_id, channels=1,
                                         samplerate=SAMPLE_RATE, dtype="float32")
        except Exception as exc:
            raise RuntimeError(
                "The chosen microphone/input does not accept 16 kHz mono via PortAudio. "
                "Run --list-devices and try another recording device. "
                "Device sample-rate conversion is not yet implemented in Phase 1."
            ) from exc
        return self.sd.InputStream(device=self.device_id, channels=1,
                                   samplerate=SAMPLE_RATE, blocksize=BLOCK_SAMPLES,
                                   dtype="float32", callback=self._callback)


class SpeechChunker:
    """Incrementally collect voiced phrases using Silero's VADIterator."""
    def __init__(self, threshold: float, silence_ms: int,
                 max_segment_sec: float, min_segment_sec: float,
                 vad=None):
        import torch
        self.torch = torch
        if vad is None:
            from silero_vad import load_silero_vad, VADIterator
            print("Loading Silero VAD ...", flush=True)
            vad = VADIterator(load_silero_vad(onnx=False), threshold=threshold,
                              sampling_rate=SAMPLE_RATE,
                              min_silence_duration_ms=silence_ms,
                              speech_pad_ms=40)
        self.vad = vad
        self.history: deque[np.ndarray] = deque(maxlen=8)  # 256 ms pre-roll
        self.active = False
        self.frames: list[np.ndarray] = []
        self.max_frames = max(2, int(max_segment_sec * SAMPLE_RATE / BLOCK_SAMPLES))
        self.min_samples = int(min_segment_sec * SAMPLE_RATE)

    def push(self, frame: np.ndarray) -> np.ndarray | None:
        event = self.vad(self.torch.from_numpy(frame))
        if self.active:
            self.frames.append(frame)
        elif event is not None and "start" in event:
            self.active = True
            self.frames = list(self.history) + [frame]

        self.history.append(frame)
        if not self.active:
            return None
        if event is not None and "end" in event:
            return self.flush()
        if len(self.frames) >= self.max_frames:
            # Keep VAD state when forcing a chunk boundary. Otherwise nonstop
            # speech would be lost until a new 'start' event was produced.
            result = np.concatenate(self.frames).astype(np.float32, copy=False)
            self.frames = self.frames[-3:]  # ~96 ms overlap between chunks
            return result if len(result) >= self.min_samples else None
        return None

    def flush(self) -> np.ndarray | None:
        if not self.active:
            return None
        result = np.concatenate(self.frames).astype(np.float32, copy=False)
        self.active = False
        self.frames = []
        return result if len(result) >= self.min_samples else None
