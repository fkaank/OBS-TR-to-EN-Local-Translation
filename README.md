# StreamTranslation

**Self-hosted, AI-assisted Turkish-to-English live subtitles for OBS Studio.**

StreamTranslation captures spoken Turkish, transcribes it locally with a speech-recognition model, translates the transcript into English with a separate translation model, and shows both languages in an OBS Browser Source. It can also send completed subtitle events over a private network connection to a second PC running a lightweight OBS client.

> **Project status:** Working prototype (Phase 3.1 + bilingual OBS overlay). Local transcription/translation and OBS rendering have been tested on Windows. Remote **subtitle delivery** is implemented; remote **microphone audio streaming** is not implemented yet.

## How it works

```text
                   HOST PC (runs the AI models)
                   ----------------------------
Turkish microphone audio
          |
          v
   Silero VAD (speech detection / segmentation)
          |
          v
   faster-whisper / Whisper Large V3 Turbo
          |
          v
   Turkish transcript
          |
          v
   Helsinki-NLP OPUS-MT TC-BIG (Turkish -> English)
          |
          v
   Translation event (Turkish text + English text)
          |
          +--------------------> Local OBS Browser Source
          |
          +---- WebSocket over Tailscale ----> Remote client PC
                                                   |
                                                   v
                                          Local OBS Browser Source
```

**The two AI stages are deliberately separate:** Whisper transcribes into **Turkish** (`task="transcribe"`, `language="tr"`); the translation model converts that text into **English**. Whisper's own speech-to-English translation mode is not used.

## Features

- **Fully local AI inference on the host** after initial model downloads; no paid transcription or translation API required.
- **Turkish speech recognition** using Whisper Large V3 Turbo through `faster-whisper`.
- **Turkish -> English translation** using a dedicated Helsinki-NLP OPUS-MT model.
- **Continuous microphone capture** with Silero voice activity detection (VAD).
- **Bilingual OBS overlay:** Turkish above English, with distinct fonts, colors, and sizes.
- **Adaptive reading time:** longer subtitles stay visible longer; incoming captions wait briefly rather than immediately replacing the current caption.
- **Backpressure handling:** bounded queues favor recent audio when inference falls behind, rather than accumulating an ever-growing delay.
- **Narrow hallucination blacklist:** filters known standalone phantom captions (including variants of “Altyazı M.K.”). This is a pragmatic filter, not a general hallucination cure.
- **Remote subtitle receiver:** sends completed subtitles from host to client over WebSockets, typically via Tailscale. The client does not need a GPU or AI model weights.
- **Diagnostics and demo mode** for testing connections and overlays without running the AI models.

## Current scope

| Capability | Status |
| --- | --- |
| Host microphone -> Turkish transcription | Implemented |
| Turkish transcription -> English translation | Implemented |
| Local OBS bilingual subtitle overlay | Implemented |
| Word-count-based subtitle display duration | Implemented |
| Queue overflow handling and inference diagnostics | Implemented |
| Host -> remote PC subtitle events | Implemented |
| Remote client's OBS overlay | Implemented |
| Client microphone -> host AI inference | **Planned (Phase 3.2)** |
| Desktop-audio capture and a graphical control panel | Planned |
| Native OBS plugin | Optional / future |

**Important:** In the current remote setup, the **host microphone** is the audio source. The remote client receives **text**, not remote microphone audio. The client is a subtitle receiver, not yet an audio sender.

## Requirements

### AI host

- Windows 10/11, 64-bit; Python **3.11** recommended for the current prototype.
- NVIDIA GPU for the default `faster-whisper` CUDA configuration. Development/testing hardware: **RTX 4070 Ti SUPER (16 GB VRAM)** and **32 GB RAM**.
- Compatible NVIDIA driver and the **CUDA 12 cuBLAS + cuDNN 9** runtime libraries available to the Python process.
- A working microphone; OBS Studio if you want subtitles on stream.
- Internet access for the **first model download**; inference runs locally afterward with cached model files.

The translator runs on **CPU by default**, while Whisper runs on the **NVIDIA GPU**. Other hardware configurations may work but have not been the primary target of this project.

### Lightweight remote client

- Windows 10/11 and Python 3.11.
- Tailscale connectivity to the host (or another working private network route).
- OBS Studio if displaying subtitles.
- **No GPU, CUDA, PyTorch, Whisper, or translation-model download needed.**

## Quick start: local host (Windows CMD)

Run these commands in **Command Prompt (CMD)** from the project root, where the `streamtranslation` directory and `requirements.txt` are located.

### 1. Install dependencies

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The CPU PyTorch wheel is intentional for the default translation/VAD configuration. `faster-whisper` uses a separate CUDA-enabled CTranslate2 backend. Make sure its NVIDIA runtime DLL requirements are satisfied before running GPU transcription.

### 2. Check your setup

```bat
.venv\Scripts\python.exe -m streamtranslation.main --doctor
.venv\Scripts\python.exe -m streamtranslation.main --list-devices
```

To test only the translator:

```bat
.venv\Scripts\python.exe -m streamtranslation.main --test-text "Merhaba arkadaşlar, yayına hoş geldiniz."
```

### 3. Test the OBS overlay without AI

```bat
.venv\Scripts\python.exe -m streamtranslation.main --overlay-demo
```

Open <http://127.0.0.1:8765/overlay> in a browser, or configure it as an OBS Browser Source. Press **Ctrl+C** to stop the demo.

### 4. Run live microphone translation

```bat
.venv\Scripts\python.exe -m streamtranslation.main
```

Speak Turkish into the default microphone. English translations and the original Turkish transcript will be printed in CMD and published to the local overlay. To select a particular input device, use `--list-devices` and then `--device-id NUMBER`.

## Set up OBS

In OBS Studio, add a **Browser Source**:

| Setting | Value |
| --- | --- |
| URL | `http://127.0.0.1:8765/overlay` |
| Local file | Off / unchecked |
| Width and height | Match the OBS canvas (for example, 1920 × 1080) |
| Background | Transparent |

The current overlay shows **Turkish above English** by default:

- **Turkish:** amber (`#FFD166`), serif font, 34 px.
- **English:** white (`#FFFFFF`), heavy sans-serif font, 56 px.
- **Timing:** at least 6 seconds, up to 18 seconds, adjusted for the longer of the two subtitle word counts (default reading speed 2.3 words/second).
- **Queueing:** an active subtitle finishes its display time before the next appears, subject to a small waiting queue. During extended overload, some captions can be skipped to stay reasonably close to live speech.

Customize the Browser Source with URL parameters:

```text
http://127.0.0.1:8765/overlay?position=bottom&duration=7&maxduration=22&wps=1.9&en_size=56&tr_size=34&tr_color=%23FFD166
```

| Parameter | Meaning |
| --- | --- |
| `duration` | Minimum subtitle display time (seconds) |
| `maxduration` | Maximum display time (seconds) |
| `wps` | Reading speed in words/second; smaller = longer display |
| `en_size`, `tr_size` | English/Turkish font size in pixels |
| `en_color`, `tr_color` | Hex text colors; encode `#` as `%23` |
| `en_font`, `tr_font` | `heavy`, `sans`, `serif`, `rounded`, or `mono` |
| `position` | `bottom`, `center`, or `top` |
| `original=0` | Hide Turkish and display English only |
| `box=0` | Hide the dark subtitle background |
| `pending` | Maximum captions waiting to be displayed |
| `maxwait` | Age limit for waiting captions (seconds) |
| `debug=1` | Show a small connection/status indicator |

The display duration starts when a completed translation reaches the overlay; it does **not** delay transcription until the speaker finishes a longer sentence. Live subtitle timing is a trade-off between readability and staying close to current speech.

## Remote subtitles (Phase 3.1)

Remote transport currently uses **Tailscale + WebSockets**. Both devices can be on different physical networks. The host publishes finished Turkish/English subtitle records, and the remote client hosts its **own local** OBS overlay.

### Host PC

Install networking dependencies into the working host environment if needed:

```bat
.venv\Scripts\python.exe -m pip install -r requirements-network.txt
```

Find the host's Tailscale IPv4 address:

```bat
tailscale ip -4
```

Start a network demo, replacing `HOST_TAILSCALE_IP` with the actual host Tailscale IP:

```bat
.venv\Scripts\python.exe -m streamtranslation.host --bind HOST_TAILSCALE_IP --demo
```

After the network test succeeds, start real translation using the **host microphone**:

```bat
.venv\Scripts\python.exe -m streamtranslation.host --bind HOST_TAILSCALE_IP
```

The WebSocket server defaults to TCP port **8766**. The host's local OBS overlay still uses HTTP port **8765**.

### Client PC

Use the **lightweight client package** (the host project contains the client module too, but the separate package avoids AI dependencies). In CMD from that client folder:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-client.txt
.venv\Scripts\python.exe -m streamtranslation.client --host HOST_TAILSCALE_IP --once
```

The `--once` option checks the connection and echoes a test message, then exits. For continuous subtitles:

```bat
.venv\Scripts\python.exe -m streamtranslation.client --host HOST_TAILSCALE_IP
```

On the **client's** OBS, add a Browser Source pointing to:

```text
http://127.0.0.1:8765/overlay
```

The `127.0.0.1` URL refers to the computer displaying the overlay; it is **not** the remote host's address. To get the newest bilingual appearance on an older client package, update its `streamtranslation/overlay.html` to match the current host overlay.

**Same-PC networking test:** run `python -m streamtranslation.host --demo` in one CMD window and `python -m streamtranslation.client --host 127.0.0.1 --once` in a second window. If running both overlay servers on the same PC, give the client a different port, e.g. `--overlay-port 8767`.

## Output files

The host writes these files in `output/` by default:

| File | Description |
| --- | --- |
| `original_tr.txt` | Most recent Turkish transcription |
| `translated.txt` | Most recent English translation |
| `latest.json` | Structured record for the latest completed segment |
| `subtitles.jsonl` | Append-only history of completed subtitle records |

Demo output goes to `output_demo/`. Remote client records are saved under `output_remote/`. These directories are intended to be excluded from Git.

## Reliability and limitations

- **Not word-by-word live translation.** Audio is split into speech segments; text appears after the segment is recognized and translated.
- **Speech recognition can hallucinate.** Whisper may output invented phrases from silence, noise, or music. The current narrow blacklist only suppresses specific complete phrases and can also hide those phrases if actually spoken.
- **Under load, older pending audio/subtitles may be dropped.** The system prioritizes recent speech over an ever-growing backlog. This is deliberate but can lose content.
- **Long subtitles remain visible longer**, but rapid continuous speech can still cause the display queue to drop waiting captions.
- **A watchdog reports stalled inference**, but cannot forcibly recover a stuck native CUDA operation.
- **The remote client cannot yet send microphone audio** to the AI host.
- **Network server is intended for a private Tailscale connection**, not an unrestricted public Internet endpoint.
- **OBS, NVIDIA/CUDA, and the exact audio-device behavior** depend on the installation and machine.

Useful diagnostics:

```bat
.venv\Scripts\python.exe -m streamtranslation.main --doctor
.venv\Scripts\python.exe -m streamtranslation.main --asr-hub-check
.venv\Scripts\python.exe -m streamtranslation.main --hub-check
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

If GPU transcription reports `cublas64_12.dll` or `cudnn64_9.dll` missing, check the CUDA/cuDNN installation and DLL search path. Model download errors can also arise from stale Hugging Face credentials or network access problems.

## Technology

- **Python 3.11** — core application and model orchestration.
- **[faster-whisper](https://github.com/SYSTRAN/faster-whisper)** + **[Whisper Large V3 Turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo)** — speech recognition.
- **[Silero VAD](https://github.com/snakers4/silero-vad)** — speech/silence detection.
- **[Helsinki-NLP OPUS-MT TC-BIG TR→EN](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-tr-en)** + Transformers — text translation.
- **[OBS Studio](https://obsproject.com/)** Browser Source — subtitle presentation.
- **[WebSockets](https://websockets.readthedocs.io/)** — host/client subtitle events.
- **[Tailscale](https://tailscale.com/)** — private connectivity between PCs on different networks.

Each model and third-party dependency has its **own license and usage conditions**. This repository does not bundle downloaded model weights.

## Roadmap

- [x] Phase 1 — Local Turkish transcription and English translation.
- [x] Phase 2 — OBS Browser Source subtitle overlay.
- [x] Phase 3.1 — Remote subtitle transport and lightweight receiver.
- [x] Bilingual overlay with adaptive reading time.
- [ ] Phase 3.2 — Stream **remote microphone audio** to the AI host and return translated subtitles.
- [ ] Improve segmentation, latency measurement, and recovery under heavy load.
- [ ] Desktop/companion app for device selection, language and subtitle settings, and connection controls.
- [ ] Consider a native OBS plugin if Browser Source integration proves insufficient.

## Project layout

```text
StreamTranslation/
├── streamtranslation/
│   ├── main.py           # Local pipeline / CLI
│   ├── host.py           # Host networking launcher
│   ├── client.py         # Remote subtitle receiver
│   ├── audio.py          # Microphone and VAD segmentation
│   ├── models.py         # Speech recognition and translation
│   ├── inference.py      # Inference worker
│   ├── backpressure.py   # Bounded queue / overload handling
│   ├── overlay.py        # Local subtitle HTTP server
│   ├── overlay.html      # OBS Browser Source UI
│   ├── network.py        # WebSocket protocol and server
│   ├── hallucinations.py # Narrow caption blacklist
│   └── outputs.py        # Subtitle event/file writer
├── tests/
├── requirements.txt
├── requirements-network.txt
├── requirements-client.txt
├── run_streamtranslation.cmd
├── run_host.cmd
├── run_client.cmd
└── README.md
```

The lightweight client distribution contains only the receiver and overlay components and uses `README_CLIENT.md` for its installation instructions.

## Development and contributions

This is an evolving, self-hosted prototype. Bug reports and reproducible test cases—especially for Turkish recognition, subtitle timing, and inference backpressure—are welcome. When reporting an issue, include the launch command, Python version, relevant console traceback, and whether you are running in local or host/client mode.

## License

**Project source-code license: not yet declared.** Add a `LICENSE` file before publishing the repository if you want to grant others rights to use, modify, or redistribute the project. The Whisper, Helsinki-NLP, and other dependencies/model checkpoints have independent licenses; review their respective repositories before redistribution or commercial deployment.
