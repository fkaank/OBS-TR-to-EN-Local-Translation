import sys
import types
import unittest
from unittest.mock import patch

from streamtranslation.hubdiag import run_hub_check
from streamtranslation.main import parse_args

class HubCheckTests(unittest.TestCase):
    def test_cli_flag(self):
        self.assertTrue(parse_args(["--hub-check"]).hub_check)
        self.assertTrue(parse_args(["--asr-hub-check"]).asr_hub_check)

    def test_anonymous_download(self):
        observed = {}
        def fake_download(**kwargs):
            observed.update(kwargs)
            return "cached/config.json"
        fake_hub = types.SimpleNamespace(hf_hub_download=fake_download, __version__="test")
        with patch.dict(sys.modules, {"huggingface_hub": fake_hub}):
            self.assertEqual(run_hub_check("Helsinki-NLP/opus-mt-tc-big-tr-en"), 0)
        self.assertEqual(observed['filename'], "config.json")
        self.assertIs(observed['token'], False)

    def test_failed_download_reports_status(self):
        class Forbidden(Exception):
            def __init__(self):
                super().__init__("Forbidden")
                self.response = types.SimpleNamespace(status_code=403)
        def deny(**kwargs):
            raise Forbidden()
        fake_hub = types.SimpleNamespace(hf_hub_download=deny, __version__="test")
        with patch.dict(sys.modules, {"huggingface_hub": fake_hub}):
            self.assertEqual(run_hub_check("Helsinki-NLP/opus-mt-tc-big-tr-en"), 2)

if __name__ == "__main__":
    unittest.main()
