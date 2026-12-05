import io
import wave
from pathlib import Path
from unittest.mock import MagicMock

from app.models import AudioSetting
from scripts import backfill_audio_file_metadata


def _create_wav(path: Path, duration_s: float = 0.2, sample_rate: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        n_frames = int(duration_s * sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)


def test_probe_and_extract_tags_success(tmp_path: Path) -> None:
    wav_path = tmp_path / "sound.wav"
    _create_wav(wav_path)
    meta, warnings = backfill_audio_file_metadata._probe_and_extract_tags(str(wav_path), "sound.wav")
    assert meta is not None
    assert meta["source"]["filename"] == "sound.wav"
    assert meta["stored"]["sampling_rate_hz"] == 44100
    assert "Source file details are unavailable for this existing recording" in warnings


def test_probe_and_extract_tags_failure(tmp_path: Path) -> None:
    bad_path = tmp_path / "broken.wav"
    bad_path.write_bytes(b"not an audio")
    meta, warnings = backfill_audio_file_metadata._probe_and_extract_tags(str(bad_path), "broken.wav")
    assert meta is None
    assert warnings == []


def test_backfill_metadata_runs(tmp_path: Path, monkeypatch) -> None:
    # Test when no rows need backfill
    counts = backfill_audio_file_metadata.backfill_metadata()
    assert isinstance(counts, dict)


def test_backfill_metadata_with_items(tmp_path: Path, monkeypatch) -> None:
    wav_path = tmp_path / "survey.wav"
    _create_wav(wav_path)

    fake_setting = AudioSetting(audio_setting_id=999, file_metadata=None)
    fake_rows = [(101, 999, "dir", "survey.wav", 10)]

    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows
    mock_session.get.return_value = fake_setting

    monkeypatch.setattr(backfill_audio_file_metadata, "resolve_existing_audio_media_path", lambda c, d, f: wav_path)
    monkeypatch.setattr(backfill_audio_file_metadata, "optimal_worker_count", lambda: 1)

    class MockSessionContext:
        def __enter__(self):
            return mock_session
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    counts = backfill_audio_file_metadata.backfill_metadata(batch_size=1)
    assert counts["success"] == 1
    assert fake_setting.file_metadata is not None
    mock_session.commit.assert_called()


def test_backfill_metadata_missing_files(tmp_path: Path, monkeypatch) -> None:
    fake_rows = [(101, 999, "dir", "nonexistent.wav", 10)]

    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows

    monkeypatch.setattr(backfill_audio_file_metadata, "resolve_existing_audio_media_path", lambda c, d, f: None)

    class MockSessionContext:
        def __enter__(self):
            return mock_session
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    counts = backfill_audio_file_metadata.backfill_metadata()
    assert counts["missing"] == 1


def test_backfill_metadata_parse_failed(tmp_path: Path, monkeypatch) -> None:
    bad_wav = tmp_path / "broken.wav"
    bad_wav.write_bytes(b"bad")

    fake_rows = [(101, 999, "dir", "broken.wav", 10)]
    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows

    monkeypatch.setattr(backfill_audio_file_metadata, "resolve_existing_audio_media_path", lambda c, d, f: bad_wav)
    monkeypatch.setattr(backfill_audio_file_metadata, "optimal_worker_count", lambda: 1)
    monkeypatch.setattr(backfill_audio_file_metadata, "_probe_and_extract_tags", lambda p, f: (None, []))

    class MockSessionContext:
        def __enter__(self):
            return mock_session
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    counts = backfill_audio_file_metadata.backfill_metadata()
    assert counts["parse_failed"] == 1


def test_backfill_metadata_parallel(tmp_path: Path, monkeypatch) -> None:
    wav_path = tmp_path / "survey2.wav"
    _create_wav(wav_path)

    fake_setting = AudioSetting(audio_setting_id=888, file_metadata=None)
    fake_rows = [(102, 888, "dir", "survey2.wav", 10)]

    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows
    mock_session.get.return_value = fake_setting

    monkeypatch.setattr(backfill_audio_file_metadata, "resolve_existing_audio_media_path", lambda c, d, f: wav_path)
    monkeypatch.setattr(backfill_audio_file_metadata, "optimal_worker_count", lambda: 2)

    class MockSessionContext:
        def __enter__(self):
            return mock_session
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    counts = backfill_audio_file_metadata.backfill_metadata(batch_size=1)
    assert counts["success"] == 1


def test_backfill_main_cli(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["backfill_audio_file_metadata.py", "--batch-size", "100"])
    monkeypatch.setattr(backfill_audio_file_metadata, "backfill_metadata", lambda batch_size: {"success": 5})
    backfill_audio_file_metadata.main()


def test_format_duration_formats_minutes_and_hours() -> None:
    assert backfill_audio_file_metadata.format_duration(-1) == "00:00"
    assert backfill_audio_file_metadata.format_duration(65) == "01:05"
    assert backfill_audio_file_metadata.format_duration(3661) == "01:01:01"


def test_progress_reporter_non_tty_reports_by_percent_and_interval() -> None:
    stream = io.StringIO()
    now = [0.0]

    def fake_clock() -> float:
        return now[0]

    reporter = backfill_audio_file_metadata.ProgressReporter(
        "Backfilling audio metadata",
        20,
        stream,
        fake_clock,
        percent_step=5,
        interval_seconds=30.0,
    )
    now[0] = 1.0
    reporter.advance(details="success=1, failed=0")
    # 5% reached -> prints first progress line
    assert "Backfilling audio metadata: 1/20 (5.0%)" in stream.getvalue()

    # Next item at 10% after 1s -> prints because percent increased by >= 5%
    now[0] = 2.0
    reporter.advance(details="success=2, failed=0")
    assert "Backfilling audio metadata: 2/20 (10.0%)" in stream.getvalue()

    # Final report always prints 100%
    now[0] = 10.0
    reporter.completed = 20
    reporter.finish(details="success=20, failed=0")
    # Duplicate finish is a no-op
    before_dup = stream.getvalue()
    reporter.finish(details="success=20, failed=0")
    assert stream.getvalue() == before_dup
    assert "Backfilling audio metadata: 20/20 (100.0%)" in before_dup


def test_progress_reporter_tty_uses_carriage_return() -> None:
    class FakeTTY(io.StringIO):
        def isatty(self) -> bool:
            return True

    stream = FakeTTY()
    now = [0.0]
    reporter = backfill_audio_file_metadata.ProgressReporter(
        "Resolving audio paths",
        2,
        stream,
        lambda: now[0],
        tty_interval_seconds=1.0,
    )
    now[0] = 1.5
    reporter.advance(details="found=1, missing=0")
    assert "\rResolving audio paths: 1/2 (50.0%)" in stream.getvalue()
    assert not stream.getvalue().endswith("\n")

    now[0] = 3.0
    reporter.advance(details="found=2, missing=0")
    reporter.finish(details="found=2, missing=0")
    assert stream.getvalue().endswith("\n")
    assert "Resolving audio paths: 2/2 (100.0%)" in stream.getvalue()


def test_backfill_metadata_reports_progress_and_deduplicates_settings(
    tmp_path: Path,
    monkeypatch,
) -> None:
    wav1 = tmp_path / "one.wav"
    wav2 = tmp_path / "two.wav"
    _create_wav(wav1)
    _create_wav(wav2)

    settings_by_id = {
        1001: AudioSetting(audio_setting_id=1001, file_metadata=None),
        1002: AudioSetting(audio_setting_id=1002, file_metadata=None),
    }
    # Duplicate audio_setting_id 1001 simulates media linked to two collections;
    # row with None filename should be skipped cleanly.
    fake_rows = [
        (1, 1001, "dir", "one.wav", 10),
        (1, 1001, "dir", "one.wav", 20),
        (2, 1002, "dir", "two.wav", 10),
        (3, 1003, "dir", None, 10),
    ]

    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows
    mock_session.get.side_effect = lambda model, sid: settings_by_id.get(sid)

    monkeypatch.setattr(
        backfill_audio_file_metadata,
        "resolve_existing_audio_media_path",
        lambda c, d, f: wav1 if f == "one.wav" else wav2,
    )
    monkeypatch.setattr(backfill_audio_file_metadata, "optimal_worker_count", lambda: 1)

    class MockSessionContext:
        def __enter__(self):
            return mock_session

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    stream = io.StringIO()
    ticks = iter([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    counts = backfill_audio_file_metadata.backfill_metadata(
        batch_size=1,
        stream=stream,
        clock=lambda: next(ticks, 10.0),
    )

    assert counts["success"] == 2
    assert settings_by_id[1001].file_metadata is not None
    assert settings_by_id[1002].file_metadata is not None
    output = stream.getvalue()
    assert "Resolving audio paths for 2 recording(s)..." in output
    assert "Resolving audio paths: 2/2 (100.0%)" in output
    assert "Backfilling audio metadata for 2 file(s) using 1 worker(s) (batch_size=1)..." in output
    assert "Backfilling audio metadata: 1/2 (50.0%)" in output
    assert "Backfilling audio metadata: 2/2 (100.0%)" in output


def test_backfill_metadata_parallel_streams_progress_and_batches(
    tmp_path: Path,
    monkeypatch,
) -> None:
    wav1 = tmp_path / "p1.wav"
    wav2 = tmp_path / "p2.wav"
    wav3 = tmp_path / "p3.wav"
    _create_wav(wav1)
    _create_wav(wav2)
    _create_wav(wav3)

    settings_by_id = {
        2001: AudioSetting(audio_setting_id=2001, file_metadata=None),
        2002: AudioSetting(audio_setting_id=2002, file_metadata=None),
        2003: AudioSetting(audio_setting_id=2003, file_metadata=None),
    }
    fake_rows = [
        (11, 2001, "dir", "p1.wav", 10),
        (12, 2002, "dir", "p2.wav", 10),
        (13, 2003, "dir", "p3.wav", 10),
    ]

    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = fake_rows
    mock_session.get.side_effect = lambda model, sid: settings_by_id.get(sid)

    path_map = {"p1.wav": wav1, "p2.wav": wav2, "p3.wav": wav3}
    monkeypatch.setattr(
        backfill_audio_file_metadata,
        "resolve_existing_audio_media_path",
        lambda c, d, f: path_map[f],
    )
    monkeypatch.setattr(backfill_audio_file_metadata, "optimal_worker_count", lambda: 2)

    class MockSessionContext:
        def __enter__(self):
            return mock_session

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    stream = io.StringIO()
    counts = backfill_audio_file_metadata.backfill_metadata(batch_size=1, stream=stream)

    assert counts["success"] == 3
    assert mock_session.commit.call_count == 3
    output = stream.getvalue()
    assert "Backfilling audio metadata for 3 file(s) using 2 worker(s) (batch_size=1)..." in output
    assert "Backfilling audio metadata: 3/3 (100.0%)" in output


def test_backfill_metadata_handles_no_valid_rows(monkeypatch) -> None:
    mock_session = MagicMock()
    mock_session.exec.return_value.all.return_value = [(1, None, "dir", None, 10)]

    class MockSessionContext:
        def __enter__(self):
            return mock_session

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(backfill_audio_file_metadata, "Session", lambda engine: MockSessionContext())

    stream = io.StringIO()
    counts = backfill_audio_file_metadata.backfill_metadata(stream=stream)
    assert counts == {}
    assert "No valid audio recordings require metadata backfill." in stream.getvalue()
