"""Host launcher. Phase 3.1 publishes captions; remote *audio* is Phase 3.2.

    python -m streamtranslation.host --demo
    python -m streamtranslation.host --bind HOST_TAILSCALE_IP
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Host the existing Turkish-to-English pipeline and send subtitles to a remote OBS client")
    p.add_argument("--bind", default="127.0.0.1",
                   help="Interface to listen on: 127.0.0.1 for same-PC test, or your host Tailscale IPv4 address")
    p.add_argument("--port", type=int, default=8766, help="WebSocket port, default 8766")
    p.add_argument("--demo", action="store_true", help="Send sample subtitle messages without loading AI models")
    p.add_argument("--overlay-port", type=int, default=8765, help="Local OBS overlay HTTP port")
    args, passthrough = p.parse_known_args(argv)
    from .main import main as pipeline_main
    pipeline_args = ["--network-bind", args.bind,
                     "--network-port", str(args.port),
                     "--overlay-port", str(args.overlay_port)]
    if args.demo:
        pipeline_args.append("--overlay-demo")
    pipeline_args.extend(passthrough)
    return pipeline_main(pipeline_args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
