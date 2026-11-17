import json
from pathlib import Path
import tempfile
import unittest

from streamtranslation.outputs import OutputWriter


class OutputWriterTests(unittest.TestCase):
    def test_turkish_original_english_translation_and_jsonl(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = OutputWriter(folder)
            writer.write(1, "Merhaba arkadaşlar", "Hello friends", 1.5, 0.4, 0.6)
            writer.write(2, "Nasılsınız?", "How are you?", 1.1, 0.3, 0.5)
            dest = Path(folder)
            rows = [json.loads(x) for x in (dest / "subtitles.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["original"], "Merhaba arkadaşlar")
            self.assertEqual(rows[0]["source_language"], "tr")
            self.assertEqual(rows[0]["target_language"], "en")
            self.assertEqual(rows[1]["sequence"], 2)
            self.assertEqual((dest / "original_tr.txt").read_text(encoding="utf-8").strip(), "Nasılsınız?")
            self.assertEqual((dest / "translated.txt").read_text(encoding="utf-8").strip(), "How are you?")
            self.assertEqual(json.loads((dest / "latest.json").read_text(encoding="utf-8"))["translated"], "How are you?")
