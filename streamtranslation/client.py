"""Thin subtitle receiver + local OBS overlay. Audio sending comes in Phase 3.2.

    python -m streamtranslation.client --host HOST_TAILSCALE_IP
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

from .network import DEFAULT_NETWORK_PORT, PROTOCOL_VERSION, decode_packet, encode_packet


class ClientSubtitleFiles:
    """Mirror host records to text/JSON files without invoking any AI modules."""
    def __init__(self, directory: str):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.log = self.directory / "subtitles.jsonl"

    def write(self, record: dict) -> None:
        with self.log.open("a", encoding="utf-8") as logfile:
            logfile.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._atomic_write("latest.json", json.dumps(record, ensure_ascii=False, indent=2))
        self._atomic_write("translated.txt", record["translated"] + "\n")
        self._atomic_write("original_tr.txt", record["original"] + "\n")

    def _atomic_write(self, name: str, content: str) -> None:
        target = self.directory / name
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(target)


def valid_subtitle(record) -> bool:
    return (isinstance(record, dict) and record.get("type") == "final_translation"
            and isinstance(record.get("original"), str)
            and isinstance(record.get("translated"), str)
            and len(record["original"]) <= 10000 and len(record["translated"]) <= 10000)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Receive remote subtitles and show them in local OBS")
    p.add_argument("--host", required=True, help="Host's Tailscale IP or hostname (use 127.0.0.1 to test locally)")
    p.add_argument("--port", type=int, default=DEFAULT_NETWORK_PORT, help="WebSocket port, default 8766")
    p.add_argument("--overlay-port", type=int, default=8765, help="Your own local OBS overlay port")
    p.add_argument("--no-overlay", action="store_true", help="Connection/output files only")
    p.add_argument("--once", action="store_true", help="One network handshake and echo test, then exit")
    p.add_argument("--output-dir", default="output_remote", help="Store remote subtitle records here")
    return p.parse_args(argv)


async def connect_once(args, hub, sink: ClientSubtitleFiles) -> bool:
    from websockets.asyncio.client import connect
    uri = f"ws://{args.host}:{args.port}"
    start = time.monotonic()
    print(f"Connecting to {uri} ...", flush=True)
    # Tailscale already encrypts the tunnel, so ws is only used inside that VPN.
    # Do not send this port to the public Internet.
    async with connect(uri, open_timeout=8, max_size=65536, compression=None,
                       proxy=None, ping_interval=20, ping_timeout=20) as ws:
        await ws.send(encode_packet("hello", protocol=PROTOCOL_VERSION, client="StreamTranslation"))
        first = decode_packet(await asyncio.wait_for(ws.recv(), timeout=8))
        if first.get("type") != "hello_ack" or first.get("protocol") != PROTOCOL_VERSION:
            raise RuntimeError(f"Protocol handshake failed: {first}")
        print(f"Connected! Handshake: {(time.monotonic() - start) * 1000:.0f} ms", flush=True)
        nonce = str(time.monotonic_ns())
        echo_started = time.monotonic()
        await ws.send(encode_packet("test", text="Merhaba from the remote client", nonce=nonce))
        async for raw in ws:
            packet = decode_packet(raw)
            kind = packet["type"]
            if kind == "test_ack" and packet.get("nonce") == nonce:
                print(f"Echo received: {packet.get('text')} | RTT {(time.monotonic()-echo_started)*1000:.0f} ms", flush=True)
                if args.once:
                    return True
            elif kind == "subtitle":
                record = packet.get("record")
                if valid_subtitle(record):
                    sink.write(record)
                    if hub is not None:
                        hub.publish(record)
                    print(f"REMOTE SUBTITLE [{record.get('sequence', '?')}] "
                          f"TR: {record['original']} | EN: {record['translated']}", flush=True)
            elif kind == "error":
                print(f"Host protocol error: {packet.get('message')}", file=sys.stderr, flush=True)
        raise ConnectionError("Host closed the connection")
    return False


async def run_client(args, hub, sink: ClientSubtitleFiles) -> int:
    from websockets.exceptions import ConnectionClosed
    backoff = 1
    while True:
        try:
            if await connect_once(args, hub, sink):
                return 0
            backoff = 1
        except (OSError, ConnectionError, ConnectionClosed, TimeoutError,
                asyncio.TimeoutError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            if args.once:
                print(f"Network test failed: {exc}", file=sys.stderr, flush=True)
                return 1
            print(f"Disconnected: {exc}; retrying in {backoff}s ...", flush=True)
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 10)


def main(argv=None):
    args = parse_args(argv)
    if not 1 <= args.port <= 65535 or not 1 <= args.overlay_port <= 65535:
        raise ValueError("Ports must be between 1 and 65535")
    sink = ClientSubtitleFiles(args.output_dir)
    local_overlay = None
    hub = None
    if not args.no_overlay and not args.once:
        from .overlay import OverlayServer, SubtitleHub
        hub = SubtitleHub()
        local_overlay = OverlayServer(hub, args.overlay_port)
        local_overlay.start()
    try:
        return asyncio.run(run_client(args, hub, sink))
    except KeyboardInterrupt:
        print("\nClient stopped.", flush=True)
        return 0
    finally:
        if local_overlay is not None:
            local_overlay.stop()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
