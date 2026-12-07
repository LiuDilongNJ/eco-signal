"""CLI entrypoint for running CWT ROI detection in an isolated process."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.ai.roi_detector.analyzer import detect_rois_cwt


def build_parser() -> argparse.ArgumentParser:
    """Create argument parser for the ROI detector CLI."""
    parser = argparse.ArgumentParser(description="Run scikit-maad find_rois_cwt detector.")
    parser.add_argument("--audio-path", required=True, type=Path)
    parser.add_argument("--channel", default="left", choices=["mono", "left", "right"])
    parser.add_argument("--min-freq", required=True, type=float)
    parser.add_argument("--max-freq", required=True, type=float)
    parser.add_argument("--tlen", default=2.0, type=float)
    parser.add_argument("--th", default=0.0, type=float)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute ROI detection and emit JSON to stdout."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = detect_rois_cwt(
            args.audio_path,
            min_freq=args.min_freq,
            max_freq=args.max_freq,
            tlen=args.tlen,
            th=args.th,
            channel=args.channel,
        )
    except (ValueError, RuntimeError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1

    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
