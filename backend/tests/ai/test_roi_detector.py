"""Unit tests for scikit-maad CWT ROI detector module."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import soundfile as sf

from app.ai.roi_detector import RoiDetectorAnalyzer
from app.ai.roi_detector.analyzer import (
    detect_rois_cwt,
    load_audio_channel,
    resolve_effective_flims,
)
from app.ai.roi_detector.runner import main as runner_main


def _write_tonal_audio(
    path: Path,
    *,
    sample_rate: int = 48000,
    duration_s: float = 4.0,
    tone_freq: float = 6000.0,
    tone_start_s: float = 1.0,
    tone_end_s: float = 2.0,
    stereo: bool = False,
) -> None:
    rng = np.random.default_rng(42)
    t = np.linspace(0, duration_s, int(sample_rate * duration_s), endpoint=False)
    signal = 0.005 * rng.normal(size=len(t))
    mask = (t >= tone_start_s) & (t <= tone_end_s)
    signal[mask] += 0.6 * np.sin(2 * np.pi * tone_freq * t[mask])

    if stereo:
        right = 0.005 * rng.normal(size=len(t))
        data = np.column_stack([signal, right])
    else:
        data = signal
    sf.write(str(path), data, sample_rate)


def test_detect_rois_cwt_wav_detects_synthetic_burst(tmp_path: Path):
    wav_path = tmp_path / "burst.wav"
    _write_tonal_audio(wav_path)

    result = detect_rois_cwt(
        wav_path,
        min_freq=4500.0,
        max_freq=8000.0,
        tlen=1.0,
        th=0.0,
        channel="left",
    )

    assert result["sample_rate"] == 48000
    assert result["effective_min_freq"] == 4500.0
    assert result["effective_max_freq"] == 8000.0
    assert len(result["rois"]) >= 1
    assert any(
        roi["min_t"] < 1.5 and roi["max_t"] > 1.5 and roi["min_f"] == 4500.0 and roi["max_f"] == 8000.0
        for roi in result["rois"]
    )


def test_detect_rois_cwt_flac_and_stereo_channels(tmp_path: Path):
    flac_path = tmp_path / "stereo.flac"
    _write_tonal_audio(flac_path, stereo=True)

    left_samples, left_fs = load_audio_channel(flac_path, channel="left")
    right_samples, right_fs = load_audio_channel(flac_path, channel="right")
    mono_samples, mono_fs = load_audio_channel(flac_path, channel="mono")
    assert left_fs == right_fs == mono_fs == 48000
    assert np.max(np.abs(left_samples)) > np.max(np.abs(right_samples))
    assert np.max(np.abs(mono_samples)) < np.max(np.abs(left_samples))

    result = detect_rois_cwt(
        flac_path,
        min_freq=4500.0,
        max_freq=8000.0,
        tlen=1.0,
        th=0.0,
        channel="left",
    )
    assert len(result["rois"]) >= 1


def test_detect_rois_cwt_silent_audio_returns_empty_without_stdout_pollution(tmp_path: Path, capsys):
    wav_path = tmp_path / "silence.wav"
    sf.write(str(wav_path), np.zeros(48000 * 2, dtype=float), 48000)

    result = detect_rois_cwt(
        wav_path,
        min_freq=1000.0,
        max_freq=8000.0,
        tlen=1.0,
        th=0.0,
    )

    assert result["rois"] == []
    assert capsys.readouterr().out == ""


def test_detect_rois_cwt_no_detection_high_threshold_clean_stdout(tmp_path: Path, capsys):
    wav_path = tmp_path / "quiet.wav"
    _write_tonal_audio(wav_path)

    result = detect_rois_cwt(
        wav_path,
        min_freq=4500.0,
        max_freq=8000.0,
        tlen=1.0,
        th=9999.0,
    )

    assert result["rois"] == []
    assert capsys.readouterr().out == ""


def test_resolve_effective_flims_clamps_nyquist_and_guards_errors():
    eff_min, eff_max = resolve_effective_flims(0.0, 24000.0, 48000)
    assert eff_min == 1.0
    assert eff_max == 23999.0

    with pytest.raises(ValueError, match="Nyquist limit"):
        resolve_effective_flims(24000.0, 30000.0, 48000)

    with pytest.raises(ValueError, match="too narrow"):
        resolve_effective_flims(4500.0, 4505.0, 48000)

    with pytest.raises(ValueError, match="too low"):
        resolve_effective_flims(1.0, 2.0, 4)


def test_detect_rois_cwt_tiny_tlen_raises_value_error(tmp_path: Path):
    wav_path = tmp_path / "short_tlen.wav"
    sf.write(str(wav_path), np.ones(48000, dtype=float) * 0.1, 48000)

    with pytest.raises(ValueError, match="tlen is too small"):
        detect_rois_cwt(
            wav_path,
            min_freq=1000.0,
            max_freq=8000.0,
            tlen=0.0001,
            th=0.0,
        )


def test_load_audio_channel_missing_file_raises_runtime_error(tmp_path: Path):
    with pytest.raises(RuntimeError, match="Unsupported or unreadable audio format"):
        load_audio_channel(tmp_path / "missing.wav")


def test_runner_main_success_and_error(tmp_path: Path, capsys):
    wav_path = tmp_path / "cli.wav"
    _write_tonal_audio(wav_path)

    exit_code = runner_main(
        [
            "--audio-path",
            str(wav_path),
            "--channel",
            "left",
            "--min-freq",
            "4500",
            "--max-freq",
            "8000",
            "--tlen",
            "1.0",
            "--th",
            "0.0",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"rois"' in captured.out

    err_code = runner_main(
        [
            "--audio-path",
            str(wav_path),
            "--min-freq",
            "25000",
            "--max-freq",
            "30000",
        ]
    )
    assert err_code == 1
    assert "Nyquist limit" in capsys.readouterr().err


def test_roi_detector_analyzer_subprocess_and_error_handling(tmp_path: Path):
    wav_path = tmp_path / "analyzer.wav"
    _write_tonal_audio(wav_path)
    analyzer = RoiDetectorAnalyzer()
    assert analyzer.version != ""

    completed = MagicMock(
        returncode=0,
        stdout='{"rois": [{"min_t": 1.0, "max_t": 2.0, "min_f": 4500.0, "max_f": 8000.0}], "effective_min_freq": 4500.0, "effective_max_freq": 8000.0, "sample_rate": 48000, "duration_s": 4.0}\n',
        stderr="",
    )
    with patch("app.ai.roi_detector.analyzer.run_cancellable_process", return_value=completed) as mock_run:
        res = analyzer.analyze(
            wav_path,
            min_freq=4500.0,
            max_freq=8000.0,
            tlen=1.0,
            th=0.0,
            channel="left",
        )
    assert len(res["rois"]) == 1
    assert "--min-freq" in mock_run.call_args.args[0]

    failed = MagicMock(returncode=1, stdout="", stderr="Nyquist limit exceeded")
    with patch("app.ai.roi_detector.analyzer.run_cancellable_process", return_value=failed):
        with pytest.raises(RuntimeError, match="ROI detector failed"):
            analyzer.analyze(wav_path, min_freq=4500.0, max_freq=8000.0)

    empty_stdout = MagicMock(returncode=0, stdout="   \n", stderr="")
    with patch("app.ai.roi_detector.analyzer.run_cancellable_process", return_value=empty_stdout):
        with pytest.raises(RuntimeError, match="empty output"):
            analyzer.analyze(wav_path, min_freq=4500.0, max_freq=8000.0)

    invalid_json_type = MagicMock(returncode=0, stdout="[1, 2, 3]\n", stderr="")
    with patch("app.ai.roi_detector.analyzer.run_cancellable_process", return_value=invalid_json_type):
        with pytest.raises(RuntimeError, match="JSON object"):
            analyzer.analyze(wav_path, min_freq=4500.0, max_freq=8000.0)


def test_load_audio_channel_edge_cases_and_invalid_wav(tmp_path: Path):
    corrupt_wav = tmp_path / "corrupt.wav"
    corrupt_wav.write_bytes(b"not a valid wav file")
    with pytest.raises(RuntimeError, match="Unsupported or unreadable audio format"):
        load_audio_channel(corrupt_wav, channel="unknown")

    mono_flac = tmp_path / "mono.flac"
    _write_tonal_audio(mono_flac, stereo=False)
    samples, fs = load_audio_channel(mono_flac, channel="mono")
    assert fs == 48000
    assert samples.ndim == 1


def test_resolve_effective_flims_min_ge_max_and_analyzer_version_fallback():
    with pytest.raises(ValueError, match="Effective minimum frequency"):
        resolve_effective_flims(5000.0, 4000.0, 48000)

    with patch("app.ai.roi_detector.analyzer.version", side_effect=__import__("importlib.metadata").metadata.PackageNotFoundError):
        analyzer = RoiDetectorAnalyzer()
        assert analyzer.version == "unknown"


def test_detect_rois_cwt_filters_invalid_rows(tmp_path: Path):
    import pandas as pd

    wav_path = tmp_path / "invalid_rows.wav"
    _write_tonal_audio(wav_path)
    fake_df = pd.DataFrame(
        [
            {"min_t": float("nan"), "max_t": 1.0, "min_f": 4500.0, "max_f": 8000.0},
            {"min_t": 2.0, "max_t": 1.0, "min_f": 4500.0, "max_f": 8000.0},
            {"min_t": 1.0, "max_t": 2.0, "min_f": 4500.0, "max_f": 8000.0},
        ]
    )
    with patch("app.ai.roi_detector.analyzer.maad.rois.find_rois_cwt", return_value=fake_df):
        result = detect_rois_cwt(wav_path, min_freq=4500.0, max_freq=8000.0, tlen=1.0)

    assert len(result["rois"]) == 1
    assert result["rois"][0]["min_t"] == 1.0
    assert result["rois"][0]["max_t"] == 2.0


def test_roi_detector_analyzer_real_subprocess_smoke(tmp_path: Path):
    wav_path = tmp_path / "real_subprocess.wav"
    _write_tonal_audio(wav_path)
    analyzer = RoiDetectorAnalyzer()

    result = analyzer.analyze(
        wav_path,
        min_freq=4500.0,
        max_freq=8000.0,
        tlen=1.0,
        th=0.0,
        channel="left",
    )
    assert len(result["rois"]) >= 1
