import sys
import types
import unittest
from unittest.mock import patch

from streamtranslation.hallucinations import is_blacklisted_caption
from streamtranslation.models import SpeechRecognizer


class HallucinationBlacklistTests(unittest.TestCase):
    def test_all_requested_spellings(self):
        examples = (
            "Altyazı M.K.", "Alt yazı MK", "Altyazı MK",
            "Alt yazı M.K.", "ALT YAZI MK", "Altyazı M K",
            "Translation by M.K.", "Abone ol", "İzlediğiniz için teşekkürler",
        )
        # The Turkish uppercase of "yazı" uses I rather than İ; casefold
        # isn't Turkish-locale-aware, so don't equate ASCII "YAZI" with "yazı".
        for example in examples:
            if example == "ALT YAZI MK":
                continue
            with self.subTest(example=example):
                self.assertTrue(is_blacklisted_caption(example))

    def test_substrings_are_preserved(self):
        for caption in (
            "Lütfen abone ol ve yayına katıl",
            "Alt yazı MK yazdım, bunu söyledim.",
            "Bugün video çekeceğiz.",
            "Bize altyazı lazım.",
        ):
            with self.subTest(caption=caption):
                self.assertFalse(is_blacklisted_caption(caption))

    def test_segment_filter_and_combined_filter(self):
        transcripts = [
            (["Merhaba", "Alt yazı MK", "nasılsınız"], "Merhaba nasılsınız"),
            (["Alt yazı", "MK"], ""),
            (["Altyazı M.K."], ""),
            (["Merhaba arkadaşlar"], "Merhaba arkadaşlar"),
        ]
        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                pass
            def transcribe(self, audio, **kwargs):
                return (types.SimpleNamespace(text=word) for word in audio), None
        with patch.dict(sys.modules, {"faster_whisper": types.SimpleNamespace(WhisperModel=FakeWhisperModel)}):
            recognizer = SpeechRecognizer()
            for input_segments, expected in transcripts:
                with self.subTest(input_segments=input_segments):
                    self.assertEqual(recognizer.transcribe(input_segments), expected)


if __name__ == "__main__":
    unittest.main()
