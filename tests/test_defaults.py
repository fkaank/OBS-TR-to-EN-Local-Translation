import subprocess
import sys
import unittest
from unittest.mock import patch
import types

from streamtranslation.main import parse_args
from streamtranslation.models import DEFAULT_ASR_MODEL, DEFAULT_MT_MODEL, SpeechRecognizer


class DefaultTests(unittest.TestCase):
    def test_language_pair_and_models(self):
        args = parse_args([])
        self.assertEqual(args.asr_model, "dropbox-dash/faster-whisper-large-v3-turbo")
        self.assertEqual(args.translation_model, "Helsinki-NLP/opus-mt-tc-big-tr-en")
        self.assertEqual(args.asr_device, "cuda")
        self.assertEqual(args.translation_device, "cpu")

    def test_asr_always_transcribes_turkish(self):
        calls = []
        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                calls.append(("init", args, kwargs))
            def transcribe(self, audio, **kwargs):
                calls.append(("transcribe", audio, kwargs))
                return iter([types.SimpleNamespace(text="Merhaba arkadaşlar")]), None
        with patch.dict(sys.modules, {"faster_whisper": types.SimpleNamespace(WhisperModel=FakeWhisperModel)}):
            recognizer = SpeechRecognizer()
            self.assertEqual(recognizer.transcribe("recording.wav"), "Merhaba arkadaşlar")
        self.assertEqual(calls[0][1][0], "dropbox-dash/faster-whisper-large-v3-turbo")
        self.assertIs(calls[0][2]["use_auth_token"], False)
        self.assertEqual(calls[1][2]["language"], "tr")
        self.assertEqual(calls[1][2]["task"], "transcribe")

    def test_help_no_model_imports(self):
        response = subprocess.run([sys.executable, "-m", "streamtranslation.main", "--help"],
                                  capture_output=True, text=True)
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertIn("Turkish", response.stdout)


if __name__ == "__main__":
    unittest.main()
