"""Local-only HTTP/EventSource adapter for OBS browser overlays.

This module has no AI dependencies. The hub is also a natural boundary for a
future remote-client transport; that work is intentionally out of Phase 2.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Lock, Thread
import time
from urllib.parse import urlsplit


class SubtitleHub:
    """Fan out completed subtitle events and retain one recent event for reconnects."""

    def __init__(self):
        self._lock = Lock()
        self._listeners: set[Queue] = set()
        self._latest: dict | None = None
        self._latest_at: float | None = None

    def publish(self, record: dict) -> None:
        with self._lock:
            self._latest = dict(record)
            self._latest_at = time.monotonic()
            for listener in tuple(self._listeners):
                try:
                    listener.put_nowait(self._latest)
                except Full:
                    # Recent subtitles win: no growing browser backlog.
                    try:
                        listener.get_nowait()
                    except Empty:
                        pass
                    try:
                        listener.put_nowait(self._latest)
                    except Full:
                        pass

    def subscribe(self) -> tuple[Queue, dict]:
        listener: Queue = Queue(maxsize=8)
        with self._lock:
            self._listeners.add(listener)
            age_ms = (max(0, round((time.monotonic() - self._latest_at) * 1000))
                      if self._latest_at is not None else None)
            snapshot = {"record": self._latest, "age_ms": age_ms}
        return listener, snapshot

    def unsubscribe(self, listener: Queue) -> None:
        with self._lock:
            self._listeners.discard(listener)

    def status(self) -> dict:
        with self._lock:
            return {"ok": True, "subscribers": len(self._listeners),
                    "last_sequence": self._latest.get("sequence") if self._latest else None}


class _OverlayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/overlay"):
            html = Path(__file__).with_name("overlay.html").read_bytes()
            self._send(200, "text/html; charset=utf-8", html)
        elif path == "/health":
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(self.server.hub.status()).encode("utf-8"))
        elif path == "/events":
            self._events()
        else:
            self._send(404, "text/plain; charset=utf-8", b"Not found")

    def _send(self, code: int, content_type: str, payload: bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _write_event(self, kind: str, payload: dict):
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        self.wfile.write(f"event: {kind}\ndata: {data}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _events(self):
        listener, snapshot = self.server.hub.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self._write_event("sync", snapshot)
            while True:
                try:
                    item = listener.get(timeout=10)
                except Empty:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
                    continue
                self._write_event("subtitle", {"record": item, "age_ms": 0})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass  # OBS source was hidden, refreshed or closed.
        finally:
            self.server.hub.unsubscribe(listener)

    def log_message(self, fmt, *args):
        # An OBS refresh/poll shouldn't spam the inference console.
        pass


class _ThreadedServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class OverlayServer:
    def __init__(self, hub: SubtitleHub, port: int = 8765):
        # Deliberately localhost-only. Remote transport is Phase 3.
        self.http = _ThreadedServer(("127.0.0.1", port), _OverlayHandler)
        self.http.hub = hub
        self.port = self.http.server_address[1]
        self._thread: Thread | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/overlay"

    def start(self) -> None:
        self._thread = Thread(target=self.http.serve_forever,
                              daemon=True, name="subtitle-http-server")
        self._thread.start()
        print(f"OBS Browser Source: {self.url}", flush=True)
        print(f"OBS preview/demo config: {self.url}?size=52&position=bottom&duration=6",
              flush=True)

    def stop(self) -> None:
        if self._thread is not None:
            self.http.shutdown()
            self._thread.join(timeout=3)
            self._thread = None
        self.http.server_close()
