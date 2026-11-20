"""The two independent, offline-capable AI inference backends.

Weights are downloaded from Hugging Face on first use, then cached locally.
Both inference passes are explicit: Turkish audio -> Turkish text -> English text.
"""
from __future__ import annotations

import os

DEFAULT_ASR_MODEL = "dropbox-dash/faster-whisper-large-v3-turbo"
DEFAULT_MT_MODEL = "Helsinki-NLP/opus-mt-tc-big-tr-en"
SOURCE_LANGUAGE = "tr"
TARGET_LANGUAGE = "en"


class SpeechRecognizer:
    def __init__(self, model_name: str = DEFAULT_ASR_MODEL,
                 device: str = "cuda", compute_type: str = "float16"):
        from faster_whisper import WhisperModel

        print(f"Loading ASR: {model_name} / {device} / {compute_type} ...", flush=True)
        # This is a public checkpoint. Prevent cached/expired Hugging Face
        # credentials from being attached implicitly to the download.
        try:
            self.model = WhisperModel(model_name, device=device,
                                      compute_type=compute_type,
                                      use_auth_token=False)
        except Exception as exc:
            # Include actionable context without hiding the underlying exception.
            raise RuntimeError(
                f"Unable to initialize ASR model {model_name}. "
                "For public repo access, run: "
                "python -m streamtranslation.main --asr-hub-check. "
                f"Original cause: {type(exc).__name__}: {exc}"
            ) from exc

    def transcribe(self, audio) -> str:
        # Do NOT use Whisper's built-in translation. The output must be Turkish.
        segments, _ = self.model.transcribe(
            audio,
            language=SOURCE_LANGUAGE,
            task="transcribe",
            beam_size=3,
            temperature=0,
            condition_on_previous_text=False,
            vad_filter=False,  # Audio is presegmented with Silero streaming VAD.
            no_speech_threshold=0.6,
        )
        # faster-whisper yields lazily; inference happens when iterating here.
        # Only suppress exact standalone known hallucination captions. No new
        # confidence/no-speech heuristics are applied in this patch.
        from .hallucinations import is_blacklisted_caption

        accepted = []
        for segment in segments:
            caption = segment.text.strip()
            if not caption:
                continue
            if is_blacklisted_caption(caption):
                print(f"ASR blacklist suppressed: {caption!r}", flush=True)
                continue
            accepted.append(caption)

        result = " ".join(accepted).strip()
        # Whisper may split a credit over two segments, e.g. "Alt yazı" + "MK".
        if is_blacklisted_caption(result):
            print(f"ASR blacklist suppressed: {result!r}", flush=True)
            return ""
        return result


class Translator:
    def __init__(self, model_name: str = DEFAULT_MT_MODEL,
                 device: str = "cpu"):
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA PyTorch not installed; translation defaults to CPU.")
        if device == "cpu":
            torch.set_num_threads(min(4, os.cpu_count() or 4))
        print(f"Loading Turkish -> English translator: {model_name} / {device} ...",
              flush=True)
        self.device = device
        # Explicit anonymous access: this is a public Hugging Face repository.
        # A stale saved token can otherwise turn a public-model download into 401.
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(model_name, token=False)
            # The selected TC-BIG checkpoint publishes safetensors weights.
            self.model = AutoModelForSeq2SeqLM.from_pretrained(
                model_name, use_safetensors=True, token=False).to(device).eval()
        except OSError as exc:
            # Transformers may hide the original Hugging Face HTTP error. Keep
            # the useful underlying cause and direct the user to a cheap probe.
            cause = exc.__cause__ or exc
            while getattr(cause, "__cause__", None) is not None:
                cause = cause.__cause__
            raise RuntimeError(
                f"Unable to download/load translation model {model_name}. "
                "This public repo exists; an invalid-model message can also mean "
                "the Hugging Face endpoint returned an access error. "
                "Run: python -m streamtranslation.main --hub-check. "
                f"Original cause: {type(cause).__name__}: {cause}"
            ) from exc

    def translate(self, text: str) -> str:
        if not text.strip():
            return ""
        import torch

        batch = self.tokenizer(text, return_tensors="pt", truncation=True,
                               max_length=256).to(self.device)
        with torch.inference_mode():
            result = self.model.generate(**batch, max_new_tokens=128, num_beams=4)
        return self.tokenizer.batch_decode(result, skip_special_tokens=True)[0].strip()
