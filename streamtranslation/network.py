"""Phase 3.1: small, versioned WebSocket transport for finished subtitle events.

Networking remains independent from audio/model code. Exposes a listener bound to
localhost (tests) or a single Tailscale interface IP (remote use). The host's
OutputWriter calls publish() from its inference thread.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import threading
import time
from typing import Any

PROTOCOL_VERSION = 1
DEFAULT_NETWORK_PORT = 8766
MAX_EVENT_BYTES = 65536


def encode_packet(kind: str, **fields: Any) -> str:
    return json.dumps({"type": kind, **fields}, ensure_ascii=False, separators=(",", ":"))


def decode_packet(raw: str | bytes) -> dict:
    if not isinstance(raw, str):
        raise ValueError("Only JSON text packets are supported in Phase 3.1")
    message = json.loads(raw)
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise ValueError("Expected a JSON object with a 'type' string")
    return message


class RemoteCaptionServer:
    """Thread-backed asyncio WebSocket server; no heavy AI imports."""

    def __init__(self, bind: str = "127.0.0.1", port: int = DEFAULT_NETWORK_PORT):
        if not 0 <= port <= 65535:
            raise ValueError("Network port must be between 0 and 65535")
        self.bind = bind
        self.port = port
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._startup_error: Exception | None = None
        self._clients: dict[Any, asyncio.Queue[str]] = {}
        self._latest: tuple[float, dict] | None = None

    async def _sender(self, ws, outbound: asyncio.Queue[str]) -> None:
        while True:
            await ws.send(await outbound.get())

    async def _handler(self, ws) -> None:
        outbound: asyncio.Queue[str] = asyncio.Queue(maxsize=16)
        try:
            first = decode_packet(await asyncio.wait_for(ws.recv(), timeout=8))
            if first.get("type") != "hello" or first.get("protocol") != PROTOCOL_VERSION:
                await ws.send(encode_packet("error", message="Protocol mismatch; expected hello protocol=1"))
                await ws.close(code=1002, reason="invalid hello")
                return
            # Hello is written directly before the client is registered, so it
            # always arrives before a subtitle or a test reply.
            await ws.send(encode_packet(
                "hello_ack", protocol=PROTOCOL_VERSION, server="StreamTranslation",
                features=["test", "receive_subtitles"],
                utc=datetime.now(timezone.utc).isoformat()))
            self._clients[ws] = outbound
            if self._latest is not None and time.monotonic() - self._latest[0] < 6:
                self._offer(outbound, encode_packet("subtitle", record=self._latest[1]))
            peer = ws.remote_address
            print(f"Network client connected: {peer}", flush=True)
            sender = asyncio.create_task(self._sender(ws, outbound))
            try:
                async for raw in ws:
                    try:
                        event = decode_packet(raw)
                    except (ValueError, json.JSONDecodeError):
                        self._offer(outbound, encode_packet("error", message="Expected JSON text"))
                        continue
                    if event["type"] == "test":
                        text = event.get("text", "")
                        if not isinstance(text, str):
                            text = ""
                        self._offer(outbound, encode_packet("test_ack", text=text[:1000],
                                                           nonce=event.get("nonce")))
                    elif event["type"] == "ping":
                        self._offer(outbound, encode_packet("pong", nonce=event.get("nonce")))
                    else:
                        self._offer(outbound, encode_packet(
                            "error", message="Unsupported message in Phase 3.1"))
            finally:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
        except (TimeoutError, ConnectionError, OSError, ValueError, json.JSONDecodeError):
            pass
        except Exception as exc:
            # A disconnected client shouldn't stop the host's AI pipeline.
            print(f"Network client error: {type(exc).__name__}: {exc}", flush=True)
        finally:
            self._clients.pop(ws, None)
            print("Network client disconnected", flush=True)

    @staticmethod
    def _offer(queue: asyncio.Queue[str], payload: str) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass

    def _publish_in_loop(self, record: dict) -> None:
        self._latest = (time.monotonic(), dict(record))
        data = encode_packet("subtitle", record=record)
        if len(data.encode("utf-8")) > MAX_EVENT_BYTES:
            print("WARNING: Network subtitle is too large; not sent", flush=True)
            return
        for out in self._clients.values():
            self._offer(out, data)

    def publish(self, record: dict) -> None:
        """Thread-safe call from inference or demo threads."""
        if self._loop is None or self._thread is None or not self._thread.is_alive():
            return
        try:
            self._loop.call_soon_threadsafe(self._publish_in_loop, dict(record))
        except RuntimeError:
            pass  # shutdown in progress

    async def _serve(self) -> None:
        from websockets.asyncio.server import serve
        self._stop_event = asyncio.Event()
        async with serve(self._handler, self.bind, self.port,
                         max_size=MAX_EVENT_BYTES, compression=None,
                         ping_interval=20, ping_timeout=20) as server:
            self.port = server.sockets[0].getsockname()[1]
            self._started.set()
            print(f"Remote caption server: ws://{self.bind}:{self.port}", flush=True)
            await self._stop_event.wait()
            for ws in tuple(self._clients):
                await ws.close(code=1001, reason="host shutting down")

    def _run_thread(self) -> None:
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._serve())
        except Exception as exc:
            self._startup_error = exc
            self._started.set()
        finally:
            if self._loop is not None:
                self._loop.close()
                self._loop = None

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("RemoteCaptionServer already started")
        self._started.clear()
        self._startup_error = None
        self._thread = threading.Thread(target=self._run_thread,
                                        name="remote-caption-ws", daemon=True)
        self._thread.start()
        if not self._started.wait(timeout=10):
            raise RuntimeError("WebSocket server startup timed out")
        if self._startup_error is not None:
            raise RuntimeError(
                f"Cannot listen on {self.bind}:{self.port}: {self._startup_error}"
            ) from self._startup_error

    def stop(self) -> None:
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except RuntimeError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
