"""Network integration tests; no microphones, GPUs, or Hugging Face needed."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from streamtranslation.client import ClientSubtitleFiles, valid_subtitle
from streamtranslation.main import parse_args
from streamtranslation.network import RemoteCaptionServer, decode_packet, encode_packet


class NetworkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.host = RemoteCaptionServer("127.0.0.1", 0)
        self.host.start()

    async def asyncTearDown(self):
        self.host.stop()

    async def test_handshake_echo_and_subtitle_delivery(self):
        from websockets.asyncio.client import connect
        async with connect(f"ws://127.0.0.1:{self.host.port}", proxy=None) as ws:
            await ws.send(encode_packet("hello", protocol=1))
            ack = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(ack["type"], "hello_ack")
            self.assertEqual(ack["protocol"], 1)
            await ws.send(encode_packet("test", nonce="abc", text="Merhaba"))
            echo = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(echo["type"], "test_ack")
            self.assertEqual(echo["nonce"], "abc")
            self.host.publish({"type": "final_translation", "sequence": 12,
                               "original": "Merhaba", "translated": "Hello"})
            event = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(event["type"], "subtitle")
            self.assertEqual(event["record"]["translated"], "Hello")
            await ws.send(encode_packet("ping", nonce=42))
            pong = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(pong, {"type": "pong", "nonce": 42})

    async def test_protocol_mismatch_is_rejected(self):
        from websockets.asyncio.client import connect
        async with connect(f"ws://127.0.0.1:{self.host.port}", proxy=None) as ws:
            await ws.send(encode_packet("hello", protocol=2))
            reply = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(reply["type"], "error")

    async def test_recent_subtitles_sent_to_new_connection(self):
        from websockets.asyncio.client import connect
        self.host.publish({"type": "final_translation", "sequence": 1,
                           "original": "Selam", "translated": "Hi"})
        await asyncio.sleep(0.1)
        async with connect(f"ws://127.0.0.1:{self.host.port}", proxy=None) as ws:
            await ws.send(encode_packet("hello", protocol=1))
            self.assertEqual(decode_packet(await asyncio.wait_for(ws.recv(), 3))["type"], "hello_ack")
            event = decode_packet(await asyncio.wait_for(ws.recv(), 3))
            self.assertEqual(event["record"]["sequence"], 1)


class ClientAndConfigTests(unittest.TestCase):
    def test_defaults_preserve_existing_pipeline(self):
        args = parse_args([])
        self.assertIsNone(args.network_bind)
        self.assertEqual(args.network_port, 8766)
        self.assertEqual(args.overlay_port, 8765)

    def test_remote_sink_and_validation(self):
        record = {"type": "final_translation", "sequence": 1,
                  "original": "Nasılsın?", "translated": "How are you?"}
        self.assertTrue(valid_subtitle(record))
        self.assertFalse(valid_subtitle({"type": "subtitle", "translated": "oops"}))
        with tempfile.TemporaryDirectory() as folder:
            sink = ClientSubtitleFiles(folder)
            sink.write(record)
            self.assertEqual((Path(folder)/"translated.txt").read_text(encoding="utf8"), "How are you?\n")
            self.assertEqual(json.loads((Path(folder)/"latest.json").read_text(encoding="utf8")), record)

    def test_client_help_without_ai_imports(self):
        proc = subprocess.run([sys.executable, "-m", "streamtranslation.client", "--help"],
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--host", proc.stdout)


if __name__ == "__main__":
    unittest.main()
