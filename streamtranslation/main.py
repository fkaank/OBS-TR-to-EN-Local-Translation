"""Run with: python -m streamtranslation.main --help"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import queue
import sys
import threading
import time
import traceback

from .models import DEFAULT_ASR_MODEL, DEFAULT_MT_MODEL
from .outputs import OutputWriter


@dataclass
class SpeechJob:
    index: int
    audio: object
    queued_at: float


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Offline AI pipeline: Turkish microphone/audio -> Turkish text -> English text")
    p.add_argument("--doctor", action="store_true", help="Check runtime without downloading models")
    p.add_argument("--hub-check", action="store_true",
                   help="Check translator checkpoint access without downloading weights")
    p.add_argument("--asr-hub-check", action="store_true",
                   help="Check Whisper checkpoint access without downloading weights")
    p.add_argument("--list-devices", action="store_true", help="List audio devices without models")
    p.add_argument("--device-id", type=int, help="Input device ID (default: Windows input)")
    p.add_argument("--asr-model", default=DEFAULT_ASR_MODEL,
                   help="Whisper model (default: public Dropbox CTranslate2 Turbo checkpoint)")
    p.add_argument("--asr-device", choices=["cuda", "cpu"], default="cuda")
    p.add_argument("--asr-compute-type", default="float16",
                   help="float16 for CUDA, int8 for CPU")
    p.add_argument("--translation-model", default=DEFAULT_MT_MODEL)
    p.add_argument("--translation-device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--silence-ms", type=int, default=500)
    p.add_argument("--vad-threshold", type=float, default=0.5)
    p.add_argument("--max-segment-sec", type=float, default=6.0)
    p.add_argument("--min-segment-sec", type=float, default=0.4)
    p.add_argument("--output-dir", default="output")
    p.add_argument("--overlay-port", type=int, default=8765,
                   help="Local OBS browser-source HTTP port (default: 8765)")
    p.add_argument("--no-overlay", action="store_true",
                   help="Disable the OBS browser source server during live capture")
    p.add_argument("--overlay-demo", action="store_true",
                   help="Run OBS overlay with sample subtitles; requires no AI/microphone")
    p.add_argument("--test-text", help="Translate Turkish text only, bypass microphone/ASR")
    p.add_argument("--audio-file", help="Transcribe Turkish audio file and translate to English")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.doctor:
        from .doctor import run_doctor
        run_doctor()
        return 0
    if args.hub_check:
        from .hubdiag import run_hub_check
        return run_hub_check(args.translation_model)
    if args.asr_hub_check:
        from .hubdiag import run_hub_check
        return run_hub_check(args.asr_model)
    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        return 0
    if not (1 <= args.overlay_port <= 65535):
        raise ValueError("--overlay-port must be between 1 and 65535")
    if args.overlay_demo:
        from .overlay import SubtitleHub, OverlayServer
        hub = SubtitleHub()
        server = OverlayServer(hub, args.overlay_port)
        demo = OutputWriter("output_demo", on_event=hub.publish)
        phrases = [
            ("Merhaba arkadaşlar, yayına hoş geldiniz!", "Hello everyone, welcome to the stream!"),
            ("Bugün yeni bir oyun oynuyoruz.", "Today we're playing a new game."),
            ("Bizi izlediğiniz için teşekkürler.", "Thank you for watching."),
        ]
        try:
            server.start()
            print("Demo mode: sample captions every 8 seconds. Press Ctrl+C to stop.", flush=True)
            index = 0
            while True:
                original, translated = phrases[index % len(phrases)]
                index += 1
                demo.write(index, original, translated, None, 0.0)
                time.sleep(8)
        except KeyboardInterrupt:
            print("\nStopping demo ...", flush=True)
        finally:
            server.stop()
        return 0
    if (args.max_segment_sec <= 0 or args.min_segment_sec <= 0 or
        args.silence_ms < 0 or not 0 < args.vad_threshold < 1):
        raise ValueError("Invalid VAD configuration: check segment, silence and threshold values")
    if args.asr_device == "cpu" and args.asr_compute_type == "float16":
        print("CPU ASR typically needs --asr-compute-type int8", file=sys.stderr)

    from .models import SpeechRecognizer, Translator
    output = OutputWriter(args.output_dir)
    if args.test_text is not None:
        translator = Translator(args.translation_model, args.translation_device)
        t0 = time.monotonic()
        english = translator.translate(args.test_text)
        output.write(1, args.test_text, english, None, time.monotonic() - t0)
        return 0

    recognizer = SpeechRecognizer(args.asr_model, args.asr_device,
                                  args.asr_compute_type)
    translator = Translator(args.translation_model, args.translation_device)
    if args.audio_file:
        t0 = time.monotonic()
        turkish = recognizer.transcribe(args.audio_file)
        if not turkish:
            print("No Turkish speech recognized.")
            return 0
        english = translator.translate(turkish)
        output.write(1, turkish, english, None, time.monotonic() - t0)
        return 0

    from .audio import Microphone, SpeechChunker, SAMPLE_RATE
    overlay_server = None
    overlay_hub = None
    if not args.no_overlay:
        from .overlay import SubtitleHub, OverlayServer
        overlay_hub = SubtitleHub()
        output.on_event = overlay_hub.publish
    chunker = SpeechChunker(args.vad_threshold, args.silence_ms,
                            args.max_segment_sec, args.min_segment_sec)
    mic = Microphone(args.device_id)
    jobs: queue.Queue[SpeechJob | None] = queue.Queue(maxsize=3)
    errors: queue.Queue[str] = queue.Queue()

    def worker():
        while True:
            job = jobs.get()
            try:
                if job is None:
                    return
                t0 = time.monotonic()
                turkish = recognizer.transcribe(job.audio)
                if not turkish:
                    print(f"[{job.index}] No speech recognized.", flush=True)
                    continue
                english = translator.translate(turkish)
                output.write(job.index, turkish, english,
                             round(len(job.audio) / SAMPLE_RATE, 3),
                             time.monotonic() - t0,
                             time.monotonic() - job.queued_at)
            except Exception:
                errors.put(traceback.format_exc())
                return
            finally:
                jobs.task_done()

    inference_thread = threading.Thread(target=worker, name="inference-worker", daemon=True)
    inference_thread.start()
    sequence = 0
    print("\nListening for Turkish speech. Press Ctrl+C to stop.\n", flush=True)

    def enqueue(audio):
        nonlocal sequence
        if audio is None:
            return
        sequence += 1
        try:
            jobs.put_nowait(SpeechJob(sequence, audio, time.monotonic()))
        except queue.Full:
            print("WARNING: Inference queue full; dropping a phrase to avoid growing delay.",
                  file=sys.stderr, flush=True)

    try:
        if overlay_hub is not None:
            overlay_server = OverlayServer(overlay_hub, args.overlay_port)
            overlay_server.start()
        with mic.stream():
            while True:
                try:
                    raise RuntimeError(errors.get_nowait())
                except queue.Empty:
                    pass
                if not inference_thread.is_alive():
                    raise RuntimeError("Inference worker stopped unexpectedly")
                try:
                    block = mic.blocks.get(timeout=0.15)
                except queue.Empty:
                    continue
                enqueue(chunker.push(block))
                if mic.input_status:
                    print(f"Audio input: {mic.input_status}", file=sys.stderr, flush=True)
                    mic.input_status = None
    except KeyboardInterrupt:
        print("\nStopping microphone ...", flush=True)
    finally:
        enqueue(chunker.flush())
        if mic.dropped_blocks:
            print(f"WARNING: dropped {mic.dropped_blocks} microphone buffers.", file=sys.stderr)
        if inference_thread.is_alive():
            jobs.put(None)
            inference_thread.join()
        if overlay_server is not None:
            overlay_server.stop()
        if not errors.empty():
            raise RuntimeError(errors.get())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
