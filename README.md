# StreamTranslation – Phase 2: Local OBS subtitles (Windows 10)

This version **extends Phase 1 v1.2**. It keeps the same Turkish microphone →
Whisper Large V3 Turbo → Turkish transcript → Helsinki-NLP TC-BIG Turkish-to-English
translation pipeline. The new addition is a local HTTP server that pushes
finished English subtitles to a transparent OBS Browser Source in real time.

**No OBS plugin or network account is needed.** The HTTP server listens on
`127.0.0.1` only (your own PC). Remote access for your friend will be Phase 3.

## Quick start: preview OBS *without* AI models (Windows CMD)

1. **Unzip the Phase 2 project.** Since your Phase 1 installation already works,
   the simplest upgrade is to copy the **contents** of this ZIP folder over the
   contents of your existing working Phase 1 project. Accept file replacement,
   but **do not delete or move your existing `.venv`**. No extra pip packages
   are needed. If you prefer an entirely separate folder, create a fresh `.venv`
   there using the installation commands below; virtual environments aren't
   generally portable between directory paths.
2. Open **Command Prompt (CMD)** in your updated working project folder.
3. Run:

```bat
.venv\Scripts\activate.bat
python -m streamtranslation.main --overlay-demo
```

Or equivalently:

```bat
run_streamtranslation.cmd --overlay-demo
```

4. Open this URL in Chrome/Edge to preview the caption animation:

```text
http://127.0.0.1:8765/overlay?size=54&position=bottom&duration=6
```

You should see a new sample English subtitle every **8 seconds**, which
automatically disappears after **6 seconds**. Press Ctrl+C in CMD to stop.
The demo logs only to `output_demo/` so it won't overwrite real outputs.

## Add to OBS Studio

1. Start the demo command above or start the real microphone pipeline below.
2. In OBS, select a scene, choose **Sources → + → Browser**.
3. **Uncheck Local file**, then set URL to:

```text
http://127.0.0.1:8765/overlay?size=54&position=bottom&duration=6
```

4. Set **Width 1920, Height 1080** for a 1920×1080 canvas (or match your canvas
   size). The page is transparent; leave Custom CSS at the OBS default.
5. Click OK. OBS subtitles appear on the chosen scene in sync with the server.

If you use a 2560×1440 canvas, set the browser width and height accordingly.
The browser source can be moved/resized like other OBS sources.

**Customization:** Add URL query parameters (don't put spaces in the URL):

| Parameter | Example | Meaning |
|---|---|---|
| `size` | `size=60` | English font size in px, 18–120 (default 54) |
| `position` | `position=top` | `top`, `center`, or `bottom` (default bottom) |
| `duration` | `duration=8` | On-screen seconds, 1–30 (default 6) |
| `original` | `original=1` | Also show smaller original Turkish under English |
| `box` | `box=0` | Remove dark translucent subtitle box |
| `debug` | `debug=1` | Show connection status for troubleshooting |

For example, bilingual top-of-screen captions:

```text
http://127.0.0.1:8765/overlay?size=48&position=top&duration=8&original=1
```

The page uses `EventSource` / Server-Sent Events. It immediately displays a new
final translation without polling the text output; it also hides subtitles
when their timeout passes, and on OBS refresh it does not replay an expired
subtitle. To test the local service outside OBS, visit:

```text
http://127.0.0.1:8765/health
```

You should see `"ok": true` and (after a demo phrase) a sequence number.

## Run with your working microphone and both AI models

In the new project directory with your existing environment:

```bat
.venv\Scripts\activate.bat
python -m streamtranslation.main
```

Or simply:

```bat
run_streamtranslation.cmd
```

The CLI will print `OBS Browser Source: http://127.0.0.1:8765/overlay`.
Use the same URL in your OBS Browser Source. Speak **Turkish**; after each
speech pause you should see **English** subtitles. The first AI always
transcribes in Turkish; the second AI translates that text into English.

If 8765 is in use:

```bat
python -m streamtranslation.main --overlay-port 8766
```

Update your OBS URL to `http://127.0.0.1:8766/overlay`.
To fall back to the Phase 1 console+file workflow:

```bat
python -m streamtranslation.main --no-overlay
```

Other Phase 1 commands (`--doctor`, `--list-devices`, `--test-text`,
`--audio-file`, `--asr-hub-check`, `--hub-check`) are retained. The overlay
server is started only during **live microphone** mode or `--overlay-demo`,
not `--test-text` or `--audio-file`.

## Installation if you do **not** already have `.venv`

Install Python 3.11 64-bit, then in **CMD**:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For GPU Whisper inference your NVIDIA CUDA 12 cuBLAS and cuDNN 9
configuration from the working Phase 1 environment must remain available.
Phase 2's HTTP overlay uses only Python's **standard library** and requires
no additional pip packages.

## Architecture and limitations

```text
Turkish microphone
   ↓ Silero VAD
Whisper Turbo (GPU) → Turkish text
   ↓
OPUS-MT TC-BIG (CPU) → English translation
   ├── OutputWriter: output/*.txt + JSON files
   └── SubtitleHub: in-memory latest event + bounded subscriber queues
          ↓
     Local HTTP server: /overlay, /events, /health
          ↓
     OBS Browser Source (English + optional Turkish)
```

Each subtitle is shown after its phrase is **finalized**, not as a word-by-word
partial transcript. Subtitle disappearance is browser-side; `translated.txt`
still contains the last translation for backward compatibility. The HTTP
server listens only on localhost. Future network clients will connect through
an explicit remote adapter in Phase 3, not by exposing the browser server.

The UI uses `textContent` so spoken words cannot inject arbitrary HTML.
A bounded in-memory fanout queue avoids unbounded overlay lag if a client
stalls. No Flask, Node.js, or separate OBS plugin is required.

## Tests (no microphone or model downloads required)

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Caveats

- The source and HTTP tests are runnable here, but **actual OBS rendering and
  Windows GPU/audio integration have to be checked on your machine**.
- Browser Source updates are finished sentence/phrase translations only, so
  speech-to-subtitle delay also includes the VAD pause threshold and AI time.
- If the overlay doesn't show, try the `--overlay-demo` command, open the URL
  in a normal browser, check `/health`, add `debug=1` to the OBS URL, and match
  the Browser Source Width/Height to your scene.
- If OBS is on a *different PC*, `127.0.0.1` will refer to that PC, not the
  host. Remote/client support is deliberately **not part of Phase 2**.

References:
- https://obsproject.com/kb/Browser-Source
- https://github.com/SYSTRAN/faster-whisper
- https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-tr-en
