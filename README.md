# StreamTranslation — Phase 3.1: host/client networking (Windows CMD)

**What works in v3.0:** the existing Turkish microphone → Whisper Large V3 Turbo → Turkish transcript → Helsinki-NLP TC-BIG Turkish-to-English translator → local OBS overlay pipeline is preserved. Additionally, the host can send *completed English subtitle events* to a separate lightweight Windows client across Tailscale. The client opens a local OBS Browser Source and writes `output_remote` files. The model weights and GPU remain on the host.

**Not included yet:** streaming the friend's microphone audio to the host. That is Phase **3.2**. For now, when the host is in real mode, the **host's microphone** produces the subtitles. In demo mode, the host publishes sample translations, so neither computer needs to use the AI models to test networking.

## Upgrading your working host (Windows 10, RTX 4070 Ti SUPER)

1. Make a backup of the working Phase 2 folder.
2. Extract this ZIP and copy its **contents** over the working Phase 2 folder. Keep your working `.venv`, downloaded model cache, CUDA configuration, and `output` directory.
3. Open **CMD** in the working host folder and run:

```bat
.venv\Scripts\activate.bat
python -m pip install -r requirements-network.txt
python -m unittest discover -s tests -v
```

The new network requirement is only `websockets`. You do **not** have to reinstall your tested torch/CUDA/faster-whisper environment.

## A. Same-PC smoke test (before Tailscale)

Open **two separate CMD windows** in the host folder. In the first CMD:

```bat
.venv\Scripts\activate.bat
python -m streamtranslation.host --demo
```

This starts a demo WebSocket server on `127.0.0.1:8766` and the original local OBS overlay on `127.0.0.1:8765`.

In the second CMD (same folder):

```bat
.venv\Scripts\activate.bat
python -m streamtranslation.client --host 127.0.0.1 --once
```

Expected output includes `Connected!` and `Echo received` with a round-trip time. This checks transport only; it then exits.

To check **remote-client-style subtitles on the same computer**, leave the first CMD running and start this in the second:

```bat
python -m streamtranslation.client --host 127.0.0.1 --overlay-port 8767
```

Visit `http://127.0.0.1:8767/overlay` to preview the client-side subtitle overlay. Using `8767` is necessary only because host and client are running on **one** PC and the host already uses `8765`. Press Ctrl+C in the client window when done, then in the host window.

## B. Connect two Windows PCs over the Internet

### B1. Tailscale setup (both machines)

1. Install [Tailscale for Windows](https://tailscale.com/docs/install/windows) on both machines. Windows 10 is supported.
2. Connect both devices to the same tailnet, **or** use Tailscale's [device sharing](https://tailscale.com/docs/features/sharing) to share your host with your friend's Tailscale account. This does *not* require a common physical LAN.
3. On **your host PC**, get its Tailscale IPv4 address. In CMD:

```bat
tailscale ip -4
```

If `tailscale` is not on PATH, try:

```bat
"C:\Program Files\Tailscale\tailscale.exe" ip -4
```

A typical value looks like `100.101.102.103`. **This is an example, not your actual IP.**

4. Have your friend verify the route from their PC:

```bat
tailscale ping 100.101.102.103
```

Replace the example with your *actual* host Tailscale address. Windows ICMP `ping` alone can be blocked by the Windows Firewall; use `tailscale ping` for a useful Tailscale-level check.

### B2. Start host in demo mode first

On your host PC, with the working `.venv` activated:

```bat
python -m streamtranslation.host --bind 100.101.102.103 --demo
```

**Replace** `100.101.102.103` with the host Tailscale IP. Leave the CMD open. The host's remote WebSocket port is **8766** by default.

The server binds only to the selected Tailscale address. There is no need to open router ports or publish a URL to the Internet. If Windows Firewall prompts, permit the incoming connection for the Python interpreter on the appropriate Tailscale network; don't disable the firewall.

### B3. Install the lightweight client on your friend's PC

Send your friend the separate **StreamTranslation_Phase3_Client_v3_0.zip**. They only need Python 3.11 and Tailscale; they do not need CUDA, PyTorch, Whisper, or translation-model files.

In CMD inside the extracted client directory:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements-client.txt
.venv\Scripts\activate.bat
```

First test the link and round trip:

```bat
python -m streamtranslation.client --host 100.101.102.103 --once
```

Expected: `Connected!`, `Echo received`, and a measured RTT. If you see a connection timeout, first confirm Tailscale access and whether Windows Firewall blocks inbound TCP **8766** on your host.

Then start the always-on client:

```bat
python -m streamtranslation.client --host 100.101.102.103
```

The friend should see incoming demo subtitles in CMD. If connection drops, the client retries with bounded backoff. `Ctrl+C` stops the client.

### B4. Configure the friend's OBS

On the **friend's own OBS**, add **Sources → + → Browser**, with **Local file unchecked**, using:

```text
http://127.0.0.1:8765/overlay?size=54&position=bottom&duration=6
```

Set Browser Source width/height equal to their OBS canvas (e.g. 1920×1080). This URL is *local to the friend's PC*, not the host. OBS should display each remote subtitle. Use the Phase 2 URL parameters (`size`, `position`, `duration`, `original`, `box`, `debug`) for styling.

### B5. Change host from demo to live translation

Stop the host demo with Ctrl+C; then restart:

```bat
python -m streamtranslation.host --bind 100.101.102.103
```

This starts the **existing host microphone** and both AI models, plus the host overlay and remote-caption server. Speak Turkish into your host's microphone. After each completed phrase, English subtitles should appear in the friend's OBS. The friend does **not** need to restart their client; it reconnects automatically.

If you prefer not to display subtitles locally on the host, you can run:

```bat
python -m streamtranslation.host --bind 100.101.102.103 --no-overlay
```

The remote caption server still works.

## New commands

| Command | Purpose |
|---|---|
| `python -m streamtranslation.host --demo` | Local-only host/network demo (no AI) |
| `python -m streamtranslation.host --bind HOST_TAILSCALE_IP --demo` | Internet networking/remote OBS demo (no AI) |
| `python -m streamtranslation.host --bind HOST_TAILSCALE_IP` | Run host microphone AI + remote caption server |
| `python -m streamtranslation.client --host HOST_TAILSCALE_IP --once` | Handshake and echo test, then exit |
| `python -m streamtranslation.client --host HOST_TAILSCALE_IP` | Receive captions and host friend's local OBS overlay |
| `python -m streamtranslation.main` | Original **Phase 2 local-only** workflow unchanged |

Host options `--port 8766`, `--overlay-port 8765`, `--device-id 1`, and other original `streamtranslation.main` flags are forwarded. The explicit low-level equivalent of host mode is `python -m streamtranslation.main --network-bind HOST_TAILSCALE_IP --network-port 8766`.

Client options include `--port 8766`, `--overlay-port 8765`, `--no-overlay`, `--once`, and `--output-dir output_remote`.

## Architecture

```text
HOST PC (Windows, GPU)                              FRIEND'S PC (Windows)
  microphone                                            (no AI required)
      |                                                     |
  Silero VAD                                             WebSocket client
      |                                                     ^
  Whisper Turbo -- Turkish text                            |
      |                                                     |
  TC-BIG Turkish -> English text                            |
      |                                                     |
  OutputWriter --+--> host local OBS                 receives completed subtitles
                 |                                     |                 |
                 +--> WebSocket server -- Tailscale --+--> local files  +--> local OBS
                      (host IP:8766)                                   (127.0.0.1:8765)
```

The network transport uses JSON text messages with protocol v1: `hello` / `hello_ack`, `test` / `test_ack`, `ping` / `pong`, and `subtitle` (which carries an existing `final_translation` record). Client packets do **not** contain audio in this phase. WebSocket outgoing queues are bounded to prevent an accumulating subtitle backlog; newly connecting clients can receive a very recent subtitle. Host and friend both save UTF-8 Turkish/English files.

## Diagnostics and limitations

- The server defaults to binding **localhost only** in `host` mode; explicitly pass your host's Tailscale address to permit the friend to connect. Do not bind it to a public-facing interface.
- The WebSocket uses `ws://` within Tailscale's encrypted tunnel. The transport itself has no separate password. Don't make port 8766 publicly reachable.
- On a real two-PC deployment, **both machines can use OBS HTTP port 8765**, since each is its own loopback interface. The client should never point its OBS Browser Source to `http://HOST_TAILSCALE_IP:8765`; it uses `127.0.0.1:8765`.
- The client currently receives final phrases, not unfinished words; the same VAD and inference delay from Phase 2 remains.
- Host real-mode AI/CUDA inference has been verified by **you** in Phase 2. The Phase 3 networking code was integration-tested here on loopback; **the two-PC Tailscale test is still to be completed on your machines**.
- If a port is occupied, change host and client `--port` together (e.g. `--port 8768`), or change the local overlay port separately on the relevant PC.
- A `ConnectionRefused` or timeout despite successful `tailscale ping` generally points to binding to the wrong IP, host server not running, firewall rules, or a mismatched port.

References:
- Tailscale Windows install: https://tailscale.com/docs/install/windows
- Tailscale device sharing: https://tailscale.com/docs/features/sharing
- Tailscale CLI: https://tailscale.com/docs/reference/tailscale-cli
- Python websockets: https://websockets.readthedocs.io/en/stable/intro/examples.html
- OBS Browser Source: https://obsproject.com/kb/Browser-Source

## Coming in Phase 3.2

Capture audio on the friend's PC, stream 16-kHz audio frames to the host over this connection, run VAD/Whisper/translation on the host, return English subtitles, and add queue/backpressure controls for audio. No model change is required.
