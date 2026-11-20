StreamTranslation v3.1 — Exact Hallucination Blacklist Micro-Patch
===============================================================

This patch is based on v3.1, NOT v3.2. It does not include the
broader v3.2 confidence/no-speech filter or new VAD settings.

The exact standalone ASR captions suppressed are:
  - Abone ol
  - İzlediğiniz için teşekkürler
  - Translation by M.K.
  - Altyazı M.K. / Altyazı MK / Altyazı M K
  - Alt yazı MK / Alt yazı M.K. / Alt yazı M K

Punctuation/case is ignored for comparison, but only whole captions
are filtered, not matching words inside a longer sentence. Genuine
spoken standalone phrases with these exact words will also be suppressed.

INSTALL (Windows CMD):
1. Stop the running application. Back up your host project.
2. If you already installed v3.2, restore your v3.1 host code first.
3. Copy streamtranslation/models.py and streamtranslation/hallucinations.py
   into your host project's streamtranslation folder, overwriting models.py.
   Optionally copy tests/test_hallucination_blacklist.py to tests.
4. Keep your existing .venv, models, OBS setup, and remote client.
5. From CMD in your host project folder:

   .venv\Scripts\activate.bat
   python -m unittest discover -s tests -v
   python -m streamtranslation.main

To run remote-host mode instead:
   python -m streamtranslation.host --bind YOUR_TAILSCALE_IP

This changes only the host ASR output filter. Your translator, OBS overlay,
networking and inference-queue safeguards are untouched.
