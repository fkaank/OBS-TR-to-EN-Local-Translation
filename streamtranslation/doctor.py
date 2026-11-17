"""Windows runtime checks without loading/downloading AI model weights."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import os


def run_doctor():
    print("StreamTranslation Phase 1 — diagnostics\n")
    print(f"Python: {sys.version.split()[0]} / {platform.architecture()[0]}")
    print(f"OS: {platform.platform()}")
    print(f"Python executable: {sys.executable}\n")
    for package in ("numpy", "sounddevice", "torch", "transformers",
                    "faster_whisper", "silero_vad", "sentencepiece"):
        print(f"{package:<17} {'installed' if importlib.util.find_spec(package) else 'MISSING'}")
    print()
    tool = shutil.which("nvidia-smi")
    if tool:
        try:
            p = subprocess.run([tool, "--query-gpu=name,memory.total,driver_version",
                                "--format=csv,noheader"], capture_output=True,
                               text=True, timeout=8)
            print("NVIDIA: " + (p.stdout.strip() if p.returncode == 0 else p.stderr.strip()))
        except Exception as exc:
            print(f"NVIDIA check failed: {exc}")
    else:
        print("NVIDIA: nvidia-smi not found on PATH")
    if os.name == "nt":
        print("\nWindows CUDA library PATH check (suggestive, not a full compatibility test):")
        paths = [Path(x) for x in os.environ.get("PATH", "").split(os.pathsep) if x]
        for lib in ("cublas64_12.dll", "cudnn64_9.dll"):
            matches = [str(folder / lib) for folder in paths if (folder / lib).is_file()]
            print(f"{lib}: {matches[0] if matches else 'not found on PATH'}")
    print("\nCheck the README if GPU inference fails on first use; the NVIDIA "
          "driver alone is not enough for faster-whisper CUDA.")
