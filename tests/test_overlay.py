import json
from pathlib import Path
import tempfile
import unittest
from urllib.request import urlopen

from streamtranslation.main import parse_args
from streamtranslation.outputs import OutputWriter
from streamtranslation.overlay import OverlayServer, SubtitleHub


class OverlayTests(unittest.TestCase):
    def test_parse_args_preserve_phase1_models(self):
        args = parse_args([])
        self.assertEqual(args.overlay_port, 8765)
        self.assertFalse(args.no_overlay)
        self.assertFalse(args.overlay_demo)
        self.assertEqual(args.asr_device, 'cuda')
        self.assertEqual(args.translation_device, 'cpu')
        self.assertTrue(parse_args(['--overlay-demo']).overlay_demo)

    def test_outputwriter_broadcasts_translation(self):
        hub = SubtitleHub()
        listener, initial = hub.subscribe()
        self.assertIsNone(initial['record'])
        with tempfile.TemporaryDirectory() as folder:
            writer = OutputWriter(folder, on_event=hub.publish)
            record = writer.write(7, 'Merhaba dünya', 'Hello world', 1.1, .4)
            self.assertEqual(record['sequence'], 7)
            self.assertEqual(listener.get(timeout=1)['translated'], 'Hello world')
            self.assertEqual(json.loads((Path(folder) / 'latest.json').read_text(encoding='utf-8'))['original'], 'Merhaba dünya')
        hub.unsubscribe(listener)

    def test_snapshot_age_and_subscriber_count(self):
        hub = SubtitleHub()
        q, initial = hub.subscribe()
        self.assertIsNone(initial['age_ms'])
        self.assertEqual(hub.status()['subscribers'], 1)
        hub.publish({'sequence': 3, 'original': 'Türkçe', 'translated': 'English'})
        self.assertEqual(q.get(timeout=1)['sequence'], 3)
        q2, snapshot = hub.subscribe()
        self.assertEqual(snapshot['record']['translated'], 'English')
        self.assertGreaterEqual(snapshot['age_ms'], 0)
        hub.unsubscribe(q)
        hub.unsubscribe(q2)
        self.assertEqual(hub.status()['subscribers'], 0)

    def test_local_http_overlay_and_event_stream(self):
        hub = SubtitleHub()
        server = OverlayServer(hub, port=0)
        server.start()
        try:
            with urlopen(server.url, timeout=4) as response:
                html = response.read().decode('utf-8')
                self.assertEqual(response.status, 200)
                self.assertIn("new EventSource('/events')", html)
                self.assertIn('textContent = String(record.translated)', html)
                self.assertIn('background: transparent', html)
            with urlopen(f'http://127.0.0.1:{server.port}/health', timeout=4) as response:
                self.assertEqual(json.loads(response.read())['ok'], True)
            with urlopen(f'http://127.0.0.1:{server.port}/events', timeout=4) as response:
                self.assertTrue(response.readline().decode().startswith('event: sync'))
                self.assertTrue(response.readline().decode().startswith('data: '))
                self.assertEqual(response.readline(), b'\n')
                hub.publish({'sequence': 1, 'original': 'Merhaba', 'translated': 'Hello'})
                self.assertEqual(response.readline().decode().strip(), 'event: subtitle')
                data = response.readline().decode()
                self.assertEqual(json.loads(data.partition(': ')[2])['record']['translated'], 'Hello')
        finally:
            server.stop()

    def test_bounded_listener_favors_newest(self):
        hub = SubtitleHub()
        q, _ = hub.subscribe()
        for i in range(100):
            hub.publish({'sequence': i, 'translated': str(i)})
        values = []
        while not q.empty():
            values.append(q.get_nowait()['sequence'])
        self.assertEqual(values[-1], 99)
        self.assertLessEqual(len(values), 8)


if __name__ == '__main__':
    unittest.main()
