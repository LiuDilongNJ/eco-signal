"""ROI detector using scikit-maad continuous wavelet transform."""

from __future__ import annotations

import contextlib
import json
import math
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import maad  # type: ignore[import-untyped]
import maad.rois  # type: ignore[import-untyped]
import numpy as np
import soundfile as sf  # type: ignore[import-untyped]
from scipy.signal import kaiserord  # type: ignore[import-untyped]

from app.ai.cancellable_process import run_cancellable_process
from app.core.task_cancellation import CancellationToken

MAX_FIR_NUMTAPS = 10001
MIN_FREQUENCY_HZ = 1.0


def load_audio_channel(audio_path: Path, channel: str = "left") -> tuple[np.ndarray, int]:
    """Load one audio channel as a 1D float array along with sample rate."""
    normalized_channel = channel.strip().lower()
    if normalized_channel not in {"mono", "left", "right"}:
        normalized_channel = "left"

    if audio_path.suffix.lower() == ".wav":
        try:
            signal_data, sample_rate = maad.sound.load(str(audio_path), channel=normalized_channel)
            wav_samples = np.asarray(signal_data, dtype=float).reshape(-1)
            return wav_samples, int(sample_rate)
        except Exception as exc:
            raise RuntimeError(f"Unsupported or unreadable audio format: {audio_path}") from exc

    try:
        signal_data, sample_rate = sf.read(str(audio_path), always_2d=False)
    except Exception as exc:
        raise RuntimeError(f"Unsupported or unreadable audio format: {audio_path}") from exc

    samples = np.asarray(signal_data, dtype=float)
    if samples.ndim == 2:
        if normalized_channel == "left":
            samples = samples[:, 0]
        elif normalized_channel == "right":
            samples = samples[:, 1] if samples.shape[1] > 1 else samples[:, 0]
        else:
            samples = np.mean(samples, axis=1)
    else:
        samples = samples.reshape(-1)

    if samples.size > 0:
        samples = samples - float(np.mean(samples))
    return samples, int(sample_rate)


def resolve_effective_flims(min_freq: float, max_freq: float, fs: float) -> tuple[float, float]:
    """Validate and clamp frequency bounds strictly within (0, fs / 2)."""
    nyquist = float(fs) / 2.0
    if nyquist <= 2.0:
        raise ValueError("Audio sampling rate is too low for ROI detection")

    effective_min = max(MIN_FREQUENCY_HZ, float(min_freq))
    if effective_min >= nyquist - 1.0:
        raise ValueError(
            f"Minimum frequency ({min_freq:g} Hz) exceeds the recording Nyquist limit ({nyquist:g} Hz)"
        )

    effective_max = min(float(max_freq), nyquist - 1.0)
    if effective_min >= effective_max:
        raise ValueError("Effective minimum frequency must be less than maximum frequency")

    # Match maad.sound.sinc(atten=80, transition_bw=0.8) filter sizing to avoid huge FIR taps.
    width = (effective_max - effective_min) * 0.8
    numtaps, _ = kaiserord(80, width / nyquist)
    if int(numtaps) > MAX_FIR_NUMTAPS:
        raise ValueError("Frequency bandwidth is too narrow for CWT bandpass filtering at this sampling rate")

    return effective_min, effective_max


def detect_rois_cwt(
    audio_path: Path,
    *,
    min_freq: float,
    max_freq: float,
    tlen: float = 2.0,
    th: float = 0.0,
    channel: str = "left",
) -> dict[str, Any]:
    """Detect regions of interest using maad.rois.find_rois_cwt."""
    signal_data, fs = load_audio_channel(audio_path, channel=channel)
    eff_min, eff_max = resolve_effective_flims(min_freq, max_freq, fs)

    if tlen <= 0 or float(tlen) * fs * 0.05 < 1.0:
        raise ValueError("tlen is too small for this recording's sampling rate")

    wl = int(2 ** np.floor(np.log2(float(tlen) * fs * 0.05)))
    cwt_width = round(float(tlen) * fs / wl / 2) if wl >= 1 else 0
    if wl < 1 or cwt_width < 1:
        raise ValueError("tlen is too small for this recording's sampling rate")

    duration_s = float(len(signal_data) / fs) if fs > 0 else 0.0
    if len(signal_data) < wl * 2 or not np.any(signal_data):
        return {
            "rois": [],
            "effective_min_freq": eff_min,
            "effective_max_freq": eff_max,
            "sample_rate": int(fs),
            "duration_s": duration_s,
        }

    # Redirect maad's direct stdout warnings to stderr so subprocess JSON output stays clean.
    with contextlib.redirect_stdout(sys.stderr):
        df = maad.rois.find_rois_cwt(
            signal_data,
            fs,
            flims=(eff_min, eff_max),
            tlen=float(tlen),
            th=float(th),
            display=False,
        )

    rois: list[dict[str, float]] = []
    required_cols = {"min_t", "max_t", "min_f", "max_f"}
    if hasattr(df, "empty") and not df.empty and required_cols.issubset(set(df.columns)):
        for _, row in df.iterrows():
            min_t = float(row["min_t"])
            max_t = float(row["max_t"])
            min_f = float(row["min_f"])
            max_f = float(row["max_f"])
            if not all(math.isfinite(val) for val in (min_t, max_t, min_f, max_f)):
                continue
            if max_t <= min_t or max_f <= min_f:
                continue
            rois.append(
                {
                    "min_t": min_t,
                    "max_t": max_t,
                    "min_f": min_f,
                    "max_f": max_f,
                }
            )

    return {
        "rois": rois,
        "effective_min_freq": eff_min,
        "effective_max_freq": eff_max,
        "sample_rate": int(fs),
        "duration_s": duration_s,
    }


class RoiDetectorAnalyzer:
    """Execute CWT ROI detection in a cancellable subprocess."""

    def __init__(self) -> None:
        self._version: str | None = None

    @property
    def version(self) -> str:
        """Return installed scikit-maad version."""
        if self._version is None:
            try:
                self._version = version("scikit-maad")
            except PackageNotFoundError:
                self._version = "unknown"
        return self._version

    def analyze(
        self,
        audio_path: Path,
        *,
        min_freq: float,
        max_freq: float,
        tlen: float = 2.0,
        th: float = 0.0,
        channel: str = "left",
        cancellation_token: CancellationToken | None = None,
    ) -> dict[str, Any]:
        """Run ROI detection via runner CLI and return parsed detection metadata."""
        cmd = [
            sys.executable,
            "-m",
            "app.ai.roi_detector.runner",
            "--audio-path",
            str(audio_path),
            "--channel",
            channel,
            "--min-freq",
            str(min_freq),
            "--max-freq",
            str(max_freq),
            "--tlen",
            str(tlen),
            "--th",
            str(th),
        ]

        result = run_cancellable_process(
            cmd,
            timeout=3600,
            cancellation_token=cancellation_token,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RuntimeError(f"ROI detector failed with exit {result.returncode}: {detail}")

        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            raise RuntimeError("ROI detector produced empty output")
        parsed = json.loads(lines[-1])
        if not isinstance(parsed, dict):
            raise RuntimeError("ROI detector output must be a JSON object")
        return parsed
