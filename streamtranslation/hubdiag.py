"""Check access to a public HF model without downloading model weights."""
from __future__ import annotations

import os


def run_hub_check(repo_id: str) -> int:
    print(f"Checking public Hugging Face model: {repo_id}", flush=True)
    print(f"Model page: https://huggingface.co/{repo_id}")
    print("Authentication: anonymous (public repository)")
    if os.environ.get("HF_ENDPOINT"):
        print(f"WARNING: HF_ENDPOINT is overridden: {os.environ['HF_ENDPOINT']}")
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if os.environ.get(name) == "1":
            print(f"WARNING: {name}=1 prevents online downloads")
    try:
        from huggingface_hub import hf_hub_download
        import huggingface_hub
        print(f"huggingface_hub version: {huggingface_hub.__version__}")
        path = hf_hub_download(repo_id=repo_id, filename="config.json", token=False)
        print(f"SUCCESS: config.json downloaded/accessed at {path}")
        print("Public model metadata is accessible. Proceed with the relevant model test.")
        return 0
    except Exception as exc:
        response = getattr(exc, "response", None)
        print(f"FAILED: {type(exc).__name__}: {exc}")
        if response is not None:
            print(f"HTTP status: {getattr(response, 'status_code', 'unknown')}")
        print("Open the model page in a browser, and compare with the CMD curl check:")
        print(f"curl.exe -L -I https://huggingface.co/{repo_id}/resolve/main/config.json")
        return 2
