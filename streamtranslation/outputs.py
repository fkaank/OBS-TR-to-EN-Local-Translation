"""Structured subtitle events suitable for later OBS and networking adapters."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path


class OutputWriter:
    def __init__(self, directory: str, on_event=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.log_path = self.directory / "subtitles.jsonl"
        self.on_event = on_event

    def write(self, index: int, original: str, translated: str,
              audio_seconds: float | None, inference_seconds: float,
              post_segment_latency_seconds: float | None = None):
        record = {
            "type": "final_translation",
            "sequence": index,
            "utc": datetime.now(timezone.utc).isoformat(),
            "source_language": "tr", "target_language": "en",
            "original": original, "translated": translated,
            "audio_seconds": audio_seconds,
            "inference_seconds": round(inference_seconds, 3),
            "post_segment_latency_seconds": (
                round(post_segment_latency_seconds, 3)
                if post_segment_latency_seconds is not None else None),
        }
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._atomic_write("latest.json", json.dumps(record, ensure_ascii=False, indent=2))
        self._atomic_write("translated.txt", translated + "\n")
        self._atomic_write("original_tr.txt", original + "\n")
        print(f"\n[{index}] TR  {original}\n"
              f"    EN  {translated}\n"
              f"    AI time: {inference_seconds:.2f}s"
              + (f" | after speech: {post_segment_latency_seconds:.2f}s"
                 if post_segment_latency_seconds is not None else "")
              + "\n", flush=True)
        if self.on_event is not None:
            self.on_event(record)
        return record

    def _atomic_write(self, filename: str, text: str):
        destination = self.directory / filename
        pending = destination.with_name(destination.name + ".tmp")
        pending.write_text(text, encoding="utf-8")
        pending.replace(destination)
