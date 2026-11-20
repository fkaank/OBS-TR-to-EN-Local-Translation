"""Run with: python -m streamtranslation.main --help"""
from __future__ import annotations

import argparse
import queue
import sys
import threading
import time

from .models import DEFAULT_ASR_MODEL, DEFAULT_MT_MODEL
from .outputs import OutputWriter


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
    p.add_argument("--queue-size", type=int, default=2,
                   help="Maximum waiting phrases (default 2); oldest are dropped on overload")
    p.add_argument("--max-queue-age-sec", type=float, default=6.0,
                   help="Skip phrases waiting longer than this (default 6 seconds)")
    p.add_argument("--max-consecutive-errors", type=int, default=3,
                   help="Stop with an explicit error after this many inference failures")
    p.add_argument("--inference-watchdog-sec", type=float, default=45.0,
                   help="Report and stop after a single inference call runs too long "
                        "(default 45; 0 disables)")
    p.add_argument("--output-dir", default="output")
    p.add_argument("--overlay-port", type=int, default=8765,
                   help="Local OBS browser-source HTTP port (default: 8765)")
    p.add_argument("--network-bind", default=None,
                   help="Enable remote subtitle server on this interface (use host Tailscale IP)")
    p.add_argument("--network-port", type=int, default=8766,
                   help="Remote WebSocket caption port, default 8766")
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
    if not (1 <= args.overlay_port <= 65535 and 1 <= args.network_port <= 65535):
        raise ValueError("--overlay-port and --network-port must be between 1 and 65535")
    if args.overlay_demo:
        from .overlay import SubtitleHub, OverlayServer
        hub = SubtitleHub()
        server = OverlayServer(hub, args.overlay_port)
        remote = None
        if args.network_bind is not None:
            from .network import RemoteCaptionServer
            remote = RemoteCaptionServer(args.network_bind, args.network_port)
        def publish_demo(record):
            hub.publish(record)
            if remote is not None:
                remote.publish(record)
        demo = OutputWriter("output_demo", on_event=publish_demo)
        phrases = [
            ("Merhaba arkadaşlar, yayına hoş geldiniz!", "Hello everyone, welcome to the stream!"),
            ("Bugün yeni bir oyun oynuyoruz.", "Today we're playing a new game."),
            ("Bizi izlediğiniz için teşekkürler.", "Thank you for watching."),
        ]
        try:
            server.start()
            if remote is not None:
                remote.start()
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
            if remote is not None:
                remote.stop()
            server.stop()
        return 0
    if (args.max_segment_sec <= 0 or args.min_segment_sec <= 0 or
        args.silence_ms < 0 or not 0 < args.vad_threshold < 1):
        raise ValueError("Invalid VAD configuration: check segment, silence and threshold values")
    if (args.queue_size < 1 or args.max_queue_age_sec <= 0 or
        args.max_consecutive_errors < 1 or args.inference_watchdog_sec < 0):
        raise ValueError("Queue size, max queue age and max consecutive errors must be positive")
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
    remote_server = None
    if not args.no_overlay:
        from .overlay import SubtitleHub, OverlayServer
        overlay_hub = SubtitleHub()
    if args.network_bind is not None:
        from .network import RemoteCaptionServer
        remote_server = RemoteCaptionServer(args.network_bind, args.network_port)
    def publish_live(record):
        if overlay_hub is not None:
            overlay_hub.publish(record)
        if remote_server is not None:
            remote_server.publish(record)
    output.on_event = publish_live
    chunker = SpeechChunker(args.vad_threshold, args.silence_ms,
                            args.max_segment_sec, args.min_segment_sec)
    mic = Microphone(args.device_id)
    from .backpressure import FreshSpeechQueue
    from .inference import run_inference_worker, InferenceProgress
    jobs = FreshSpeechQueue(args.queue_size, args.max_queue_age_sec)
    errors: queue.Queue[str] = queue.Queue(maxsize=1)
    progress = InferenceProgress()
    inference_thread = threading.Thread(
        target=run_inference_worker,
        args=(jobs, recognizer, translator, output, SAMPLE_RATE, errors,
              args.max_consecutive_errors, progress),
        name="inference-worker", daemon=True)
    inference_thread.start()
    sequence = 0
    last_queue_warning = 0.0
    last_queue_report = time.monotonic()
    print("\nListening for Turkish speech. Press Ctrl+C to stop.\n", flush=True)
    print(f"Inference queue: {jobs.capacity} pending phrases, "
          f"max wait {args.max_queue_age_sec:g}s (latest speech wins).", flush=True)

    def enqueue(audio):
        nonlocal sequence, last_queue_warning
        if audio is None or not inference_thread.is_alive():
            return
        sequence += 1
        before = jobs.overflow_drops
        jobs.offer(sequence, audio)
        if jobs.overflow_drops > before and time.monotonic() - last_queue_warning >= 5:
            print("WARNING: AI is slower than incoming speech; dropping the oldest "
                  f"waiting phrases. Total overflow drops: {jobs.overflow_drops}. "
                  "Capturing continues; recent speech takes priority.",
                  file=sys.stderr, flush=True)
            last_queue_warning = time.monotonic()

    try:
        if overlay_hub is not None:
            overlay_server = OverlayServer(overlay_hub, args.overlay_port)
            overlay_server.start()
        if remote_server is not None:
            remote_server.start()
        with mic.stream():
            while True:
                try:
                    raise RuntimeError(errors.get_nowait())
                except queue.Empty:
                    pass
                if not inference_thread.is_alive():
                    raise RuntimeError("Inference worker stopped unexpectedly")
                active = progress.current()
                if (active is not None and args.inference_watchdog_sec > 0 and
                    active[1] > args.inference_watchdog_sec):
                    raise RuntimeError(
                        f"Inference watchdog: phrase {active[0]} has taken "
                        f"{active[1]:.1f}s (limit {args.inference_watchdog_sec:g}s). "
                        "The model backend may be hung; exiting cleanly rather "
                        "than leaving an unresponsive stream. "
                        "Check CUDA/GPU activity or raise --inference-watchdog-sec.")
                try:
                    block = mic.blocks.get(timeout=0.15)
                except queue.Empty:
                    block = None
                if block is not None:
                    enqueue(chunker.push(block))
                if mic.input_status:
                    print(f"Audio input: {mic.input_status}", file=sys.stderr, flush=True)
                    mic.input_status = None
                now = time.monotonic()
                if now - last_queue_report >= 15:
                    stats = jobs.snapshot()
                    active = progress.current()
                    activity = (f" | processing phrase {active[0]} ({active[1]:.1f}s)"
                                if active is not None else " | inference idle")
                    print("Queue status: "
                          f"pending {stats['pending']}/{stats['capacity']} | "
                          f"completed {stats['completed']} | "
                          f"overflow {stats['overflow_drops']} | "
                          f"stale {stats['stale_drops']}" + activity, flush=True)
                    last_queue_report = now
    except KeyboardInterrupt:
        print("\nStopping microphone ...", flush=True)
    finally:
        # Never block shutdown by inserting a sentinel into a full queue.
        jobs.stop()
        inference_thread.join(timeout=3)
        if inference_thread.is_alive():
            print("WARNING: inference is still running; background worker is "
                  "daemonized so shutdown will not hang indefinitely.",
                  file=sys.stderr, flush=True)
        if mic.dropped_blocks:
            print(f"WARNING: dropped {mic.dropped_blocks} microphone buffers.",
                  file=sys.stderr, flush=True)
        stats = jobs.snapshot()
        print(f"Final queue: completed={stats['completed']} "
              f"overflow={stats['overflow_drops']} stale={stats['stale_drops']} "
              f"shutdown_discarded={stats['shutdown_drops']}", flush=True)
        if remote_server is not None:
            remote_server.stop()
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
