# StreamTranslation v3.0 — lightweight remote subtitle client (Windows CMD)

**This version receives English subtitles from the host and displays them locally in OBS.** Your microphone is **not yet streamed** to the host: that will be the next version, Phase 3.2.

## Requirements

- Windows 10/11 and Python 3.11 (64-bit)
- [Tailscale](https://tailscale.com/docs/install/windows) installed and connected to the host (same tailnet, or host shared via Tailscale)
- The host PC running `python -m streamtranslation.host --bind HOST_TAILSCALE_IP --demo` (or without `--demo` for real host-mic subtitles)
- No NVIDIA GPU, CUDA, Whisper, PyTorch, translation models, or OBS plugin needed here

## Install in Command Prompt (CMD)

Open CMD inside the extracted client directory and run:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-client.txt
.venv\Scripts\activate.bat
```

Ask the host for their Tailscale IPv4 address (`tailscale ip -4`). Replace `100.101.102.103` below with the actual value.

```bat
python -m streamtranslation.client --host 100.101.102.103 --once
```

You should see `Connected!` and `Echo received`. If not, check Tailscale connectivity and whether host TCP port 8766 is reachable.

## Receive live remote captions

```bat
python -m streamtranslation.client --host 100.101.102.103
```

Keep CMD open. The client automatically reconnects after an interruption and saves captions in `output_remote/`.

In your **own** OBS, add a Browser Source (Local file unchecked), set dimensions to your canvas, and use:

```text
http://127.0.0.1:8765/overlay?size=54&position=bottom&duration=6
```

This URL refers to **your own PC**, not the host. To troubleshoot the local overlay, open `http://127.0.0.1:8765/health` in Chrome/Edge. Press Ctrl+C to stop the client.

**Demo vs live:** the host's `--demo` command sends example subtitles without AI or a microphone. When the host switches to real mode, subtitles come from **their microphone** for now. Phase 3.2 will let your own microphone be processed by their AI host.
