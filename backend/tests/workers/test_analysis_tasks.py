"""Unit tests for AI analysis worker tasks."""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.enums import QueueStatus
from app.models.model_run import ModelRun
from app.models.system import Queue
from app.workers.tasks.analysis import (
    analyze_acoustic_index,
    analyze_batdetect,
    analyze_birdnet,
)


@pytest.mark.anyio
class TestAnalysisTasksAdditional:
    """Tests for analysis worker queue lifecycle and error handling."""

    async def test_analyze_birdnet_queue_not_found(self):
        mock_session = MagicMock()
        mock_session.get.return_value = None

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            result = await analyze_birdnet(ctx={}, queue_id=999, audio_path="test.wav")

        assert result == {"error": "Queue not found"}

    async def test_analyze_birdnet_no_media_id(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1, status=QueueStatus.RUNNING)
        mock_session.get.return_value = queue

        mock_service = MagicMock()
        mock_service.birdnet.analyze.return_value = [{"species": "S1", "confidence": 0.9}]

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                result = await analyze_birdnet(ctx={}, queue_id=1, audio_path="test.wav", media_id=None)

        assert result["status"] == "completed"
        assert result["detection_count"] == 1
        assert result["annotation_count"] == 0

    async def test_analyze_birdnet_error(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1, status=QueueStatus.RUNNING)
        mock_session.get.return_value = queue

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service") as mock_service:
                mock_service.analyze_and_store_birdnet.side_effect = Exception("Crash")
                result = await analyze_birdnet(ctx={}, queue_id=1, audio_path="test.wav", media_id=1)

        assert "error" in result
        assert queue.status == 3
        assert "Crash" in queue.error

    async def test_analyze_batdetect_queue_not_found(self):
        mock_session = MagicMock()
        mock_session.get.return_value = None

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            result = await analyze_batdetect(ctx={}, queue_id=999, audio_path="test.wav", media_id=10)

        assert result == {"error": "Queue not found"}

    async def test_analyze_batdetect_error(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1, status=QueueStatus.RUNNING)
        mock_session.get.return_value = queue

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service") as mock_service:
                mock_service.analyze_and_store_batdetect.side_effect = Exception("Crash")
                result = await analyze_batdetect(ctx={}, queue_id=1, audio_path="test.wav", media_id=10)

        assert "error" in result
        assert queue.status == 3

    async def test_analyze_acoustic_index_success(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1)
        mock_session.get.return_value = queue

        mock_service = MagicMock()
        mock_service.analyze_and_store_acoustic_index.return_value = {"stored_count": 5, "ACI_sum": 123}

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=1,
                    audio_path="test.wav",
                    media_id=10,
                    index_id=3,
                    index_name="temporal_median",
                    params={"Nt": 512},
                    channel="right",
                    min_time=1,
                    max_time=5,
                    min_frequency=100,
                    max_frequency=9000,
                    log_id=1234,
                )

        assert result["status"] == "completed"
        assert result["stored_count"] == 5
        assert queue.status == 2
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["channel"] == "right"
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["min_time"] == 1
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["max_time"] == 5
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["min_frequency"] == 100
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["max_frequency"] == 9000
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["log_id"] == 1234
        assert mock_service.analyze_and_store_acoustic_index.call_args.kwargs["index_type_name"] == "temporal_median"

    async def test_analyze_acoustic_index_batch_media_items(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1)
        queue.total = 2
        queue.completed = 0
        mock_session.get.return_value = queue

        mock_service = MagicMock()
        mock_service.analyze_and_store_acoustic_index.side_effect = [
            {"stored_count": 5, "ACI_sum": 123},
            {"stored_count": 5, "ACI_sum": 456},
        ]

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=1,
                    media_items=[
                        {"media_id": 10, "audio_path": "test1.wav", "channel": "mono", "min_time": 0, "max_time": 5, "min_frequency": 1, "max_frequency": 9000, "filter_enabled": False},
                        {"media_id": 11, "audio_path": "test2.wav", "channel": "mono", "min_time": 0, "max_time": 5, "min_frequency": 1, "max_frequency": 9000, "filter_enabled": False},
                    ],
                    index_id=3,
                    index_name="temporal_median",
                    params={"Nt": 512},
                )

        assert result["status"] == "completed"
        assert result["stored_count"] == 10
        assert result["recordings_count"] == 2
        assert result["message"] == "temporal_median processed 2 recordings."
        assert queue.status == 2
        assert queue.completed == 2
        assert queue.total == 2
        assert mock_service.analyze_and_store_acoustic_index.call_count == 2

    async def test_analyze_acoustic_index_dispatches_acoustic_analysis(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1)
        mock_session.get.return_value = queue

        mock_service = MagicMock()
        mock_service.analyze_acoustic_selection.return_value = {
            "stored_count": 1,
            "Frequency of maximum energy": "609",
        }

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=1,
                    audio_path="test.flac",
                    media_id=10,
                    index_id=None,
                    index_name="max_frequency",
                    params={},
                    channel="mono",
                    min_time=1,
                    max_time=5,
                    min_frequency=1,
                    max_frequency=9000,
                    filter_enabled=True,
                )

        assert result["status"] == "completed"
        assert result["Frequency of maximum energy"] == "609"
        assert result["message"] == "Frequency of maximum energy: 609"
        mock_service.analyze_and_store_acoustic_index.assert_not_called()
        kwargs = mock_service.analyze_acoustic_selection.call_args.kwargs
        assert kwargs["analysis_type"] == "max_frequency"
        assert kwargs["audio_path"] == Path("test.flac")
        assert kwargs["filter_enabled"] is True

    async def test_analyze_acoustic_index_queue_not_found(self):
        mock_session = MagicMock()
        mock_session.get.return_value = None

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            result = await analyze_acoustic_index(
                ctx={},
                queue_id=999,
                audio_path="test.wav",
                media_id=10,
                index_id=1,
                index_name="acoustic_complexity_index",
            )

        assert result == {"error": "Queue not found"}

    async def test_analyze_acoustic_index_error(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1, status=QueueStatus.RUNNING)
        mock_session.get.return_value = queue

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service") as mock_service:
                mock_service.analyze_and_store_acoustic_index.side_effect = Exception("Crash")
                result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=1,
                    audio_path="test.wav",
                    media_id=10,
                    index_id=2,
                    index_name="soundscape_index",
                )

        assert "error" in result
        assert queue.status == 3

    async def test_analyze_acoustic_index_dispatches_roi_detector_single_and_batch(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=5)
        mock_session.get.return_value = queue

        mock_service = MagicMock()
        mock_service.analyze_and_store_roi_detector.return_value = {
            "stored_count": 3,
            "detection_count": 3,
            "completion_message": "ROI detector found and inserted 3 detections as annotations.",
        }

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                single_result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=1,
                    audio_path="test.wav",
                    media_id=10,
                    index_id=None,
                    index_name="roi_detector",
                    params={"min_freq": 1000, "max_freq": 8000, "tlen": 2.0, "th": 0.0},
                    channel="left",
                    min_time=0,
                    max_time=None,
                    min_frequency=1000,
                    max_frequency=None,
                )

        assert single_result["status"] == "completed"
        assert single_result["detection_count"] == 3
        assert "inserted 3 detections" in single_result["message"]
        call_kwargs = mock_service.analyze_and_store_roi_detector.call_args.kwargs
        assert call_kwargs["max_time"] is None

        queue_batch = MagicMock(spec=Queue, queue_id=2, user_id=5)
        queue_batch.total = 2
        queue_batch.completed = 0
        mock_session.get.return_value = queue_batch
        mock_service.analyze_and_store_roi_detector.reset_mock()
        mock_service.analyze_and_store_roi_detector.side_effect = [
            {"stored_count": 2, "detection_count": 2, "completion_message": "2"},
            {"stored_count": 4, "detection_count": 4, "completion_message": "4"},
        ]

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                batch_result = await analyze_acoustic_index(
                    ctx={},
                    queue_id=2,
                    media_items=[
                        {"media_id": 10, "audio_path": "a.wav", "channel": "left", "min_time": 0, "max_time": None},
                        {"media_id": 11, "audio_path": "b.wav", "channel": "mono", "min_time": 0, "max_time": 30},
                    ],
                    index_id=None,
                    index_name="roi_detector",
                    params={"min_freq": 1000, "max_freq": 8000, "tlen": 2.0, "th": 0.0},
                )

        assert batch_result["status"] == "completed"
        assert batch_result["stored_count"] == 6
        assert batch_result["recordings_count"] == 2
        assert "processed 2 recordings, found and inserted 6 detections" in batch_result["message"]
        assert queue_batch.completed == 2

    async def test_analyze_birdnet_updates_model_run_lifecycle_on_success_and_error(self):
        mock_session = MagicMock()
        queue = MagicMock(spec=Queue, queue_id=1, user_id=1, status=QueueStatus.PENDING)
        run = ModelRun(
            model_run_id=88,
            model_name="BirdNET-Analyzer",
            model_version="2.4",
            user_id=1,
            project_id=10,
            queue_id=1,
            parameters={"min_conf": 0.25},
            media_count=1,
            status="pending",
        )
        mock_session.get.side_effect = lambda model, key: queue if model is Queue else run if model is ModelRun and key == 88 else None

        mock_service = MagicMock()
        mock_service.analyze_and_store_birdnet.return_value = {
            "detection_count": 2,
            "annotation_count": 2,
        }

        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service", mock_service):
                res = await analyze_birdnet(
                    ctx={},
                    queue_id=1,
                    audio_path="test.wav",
                    media_id=5,
                    model_run_id=88,
                )

        assert res["status"] == "completed"
        assert run.status == "completed"
        assert run.started_at is not None
        assert run.ended_at is not None
        assert mock_service.analyze_and_store_birdnet.call_args.kwargs["model_run_id"] == 88

        # Now verify error transition
        run_err = ModelRun(
            model_run_id=89,
            model_name="BirdNET-Analyzer",
            model_version="2.4",
            user_id=1,
            project_id=10,
            queue_id=2,
            parameters={},
            media_count=1,
            status="pending",
        )
        queue_err = MagicMock(spec=Queue, queue_id=2, user_id=1, status=QueueStatus.PENDING)
        mock_session.get.side_effect = (
            lambda model, key: queue_err
            if model is Queue
            else run_err
            if model is ModelRun and key == 89
            else None
        )
        with patch("app.workers.tasks.analysis.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.analysis.analysis_service") as fail_service:
                fail_service.analyze_and_store_birdnet.side_effect = RuntimeError("Worker boom")
                res_err = await analyze_birdnet(
                    ctx={},
                    queue_id=2,
                    audio_path="test.wav",
                    media_id=5,
                    model_run_id=89,
                )

        assert "error" in res_err
        assert run_err.status == "error"
        assert "Worker boom" in (run_err.error or "")
        assert run_err.ended_at is not None
