"""Analysis tasks for AI model processing."""
import asyncio
import datetime
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.ai.exceptions import ModelDownloadError
from app.core.db import engine
from app.core.task_cancellation import (
    TASK_CANCELLED_MESSAGE,
    CancellationToken,
    TaskCancelledError,
)
from app.enums import QueueStatus
from app.models.system import Queue
from app.repositories import model_run_repository
from app.services.analysis_queue_message_cache import cache_analysis_queue_message
from app.services.analysis_service import analysis_service
from app.workers.exceptions import TaskRetryError

logger = logging.getLogger(__name__)

_MODEL_RETRY_DEFER = 30


def _format_analysis_completion_message(result: dict[str, Any]) -> str | None:
    completion_message = result.get("completion_message")
    if completion_message:
        return str(completion_message)

    model_name = result.get("analysis_message_model")
    if not model_name:
        if "stored_count" not in result:
            return None
        output_items = [
            f"{name}: {value}"
            for name, value in result.items()
            if name not in {"stored_count", "detection_count", "completion_message", "warning", "message", "recordings_count"}
        ]
        return ", ".join(output_items) if output_items else "Acoustic index calculation finished."

    detection_count = int(result.get("detection_count") or 0)
    annotation_count = int(result.get("annotation_count") or 0)
    recordings_count = result.get("recordings_count")
    if recordings_count is not None and recordings_count > 1:
        message = f"{model_name} processed {recordings_count} recordings, found {detection_count} detections. {annotation_count} tags were inserted."
    else:
        message = f"{model_name} found {detection_count} detections. {annotation_count} tags were inserted."

    unmatched_count = int(result.get("unmatched_species_count") or 0)
    unmatched_species = [str(species) for species in result.get("unmatched_species") or [] if species]
    if unmatched_count > 0 and unmatched_species:
        species_text = ", ".join(unmatched_species)
        message += f"({unmatched_count} tags with unmatched species: {species_text} inserted into comments)"

    warning = result.get("warning")
    if warning:
        message += f" {warning}"

    return message


def _update_annotation_count_after_merge(
    result: dict[str, Any],
    merge_count: int | None,
    *,
    keep_merged_only: bool,
) -> None:
    if not isinstance(merge_count, int):
        return

    original_count = int(result.get("annotation_count") or 0)
    result["annotation_count"] = merge_count if keep_merged_only else original_count + merge_count


def _mark_queue_error(queue_id: int, message: str, model_run_id: int | None = None) -> None:
    with Session(engine) as session:
        now = datetime.datetime.now(datetime.UTC)
        queue = session.get(Queue, queue_id)
        if queue and queue.status in {QueueStatus.PENDING, QueueStatus.RUNNING}:
            queue.status = QueueStatus.ERROR
            queue.error = message
            queue.stop_time = now
        if model_run_id is not None:
            model_run_repository.mark_finished(
                session,
                model_run_id,
                status="error",
                ended_at=now,
                error=message,
                allowed_statuses={"pending", "running"},
                commit=False,
            )
        session.commit()


def _mark_model_run_cancelled(model_run_id: int | None) -> None:
    if model_run_id is None:
        return
    with Session(engine) as session:
        model_run_repository.mark_finished(
            session,
            model_run_id,
            status="cancelled",
            ended_at=datetime.datetime.now(datetime.UTC),
            error=TASK_CANCELLED_MESSAGE,
            allowed_statuses={"pending", "running"},
            commit=True,
        )


async def _run_with_queue(
        task_name: str,
        queue_id: int,
        work_fn: Callable[[Session, Queue], dict[str, Any]],
        cancellation_token: CancellationToken | None = None,
        model_run_id: int | None = None,
) -> dict[str, Any]:
    """
    Common wrapper for analysis tasks.

    Handles queue and model_run lifecycle (running -> completed/error/cancelled)
    and ModelDownloadError retries so each task only defines its own work logic.
    """
    def _do_work() -> dict[str, Any]:
        with Session(engine) as session:
            queue = session.get(Queue, queue_id)
            if not queue:
                logger.error(f"Queue {queue_id} not found")
                return {"error": "Queue not found"}

            if queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                raise TaskCancelledError("Task cancellation requested")
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            if model_run_id is not None:
                model_run_repository.mark_running(
                    session,
                    model_run_id,
                    started_at=datetime.datetime.now(datetime.UTC),
                    commit=True,
                )

            logger.info(f"Starting {task_name} analysis for queue {queue_id}")

            result = work_fn(session, queue)
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            session.refresh(queue, with_for_update=True)
            if queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                raise TaskCancelledError("Task cancellation requested")
            completion_message = _format_analysis_completion_message(result)
            if completion_message:
                try:
                    cache_analysis_queue_message(queue.queue_id, completion_message)
                    result["message"] = completion_message
                except Exception:
                    logger.warning(
                        "Failed to cache analysis completion message for queue %s",
                        queue.queue_id,
                        exc_info=True,
                    )

            now = datetime.datetime.now(datetime.UTC)
            queue.status = QueueStatus.COMPLETED
            if not isinstance(queue.total, int) or queue.total <= 0:
                queue.total = 1
            queue.completed = queue.total
            queue.stop_time = now
            if model_run_id is not None:
                model_run_repository.mark_finished(
                    session,
                    model_run_id,
                    status="completed",
                    ended_at=now,
                    commit=False,
                )
            session.commit()

            return {"queue_id": queue.queue_id, "status": "completed", **result}

    try:
        return await asyncio.to_thread(_do_work)
    except TaskCancelledError:
        logger.info(f"{task_name} cancellation completed for queue {queue_id}")
        _mark_model_run_cancelled(model_run_id)
        raise
    except asyncio.CancelledError:
        logger.warning(f"{task_name} cancelled for queue {queue_id}")
        _mark_queue_error(queue_id, f"{task_name} task cancelled by worker shutdown", model_run_id=model_run_id)
        raise
    except ModelDownloadError as e:
        logger.warning(f"{task_name} model download error for queue {queue_id}, retrying: {e}")
        with Session(engine) as session:
            queue = session.get(Queue, queue_id)
            if queue:
                queue.status = QueueStatus.PENDING
            if model_run_id is not None:
                model_run_repository.mark_pending(session, model_run_id, commit=False)
            session.commit()
        raise TaskRetryError(str(e), defer=_MODEL_RETRY_DEFER)
    except Exception as e:
        logger.exception(f"{task_name} failed for queue {queue_id}")
        _mark_queue_error(queue_id, str(e), model_run_id=model_run_id)
        return {"error": str(e)}


async def analyze_birdnet(
        ctx: dict[str, Any],
        queue_id: int,
        audio_path: str = "",
        media_id: int | None = None,
        media_items: list[dict[str, Any]] | None = None,
        min_confidence: float = 0.1,
        overlap: float = 0.0,
        sensitivity: float = 1.0,
        sf_thresh: float = 0.03,
        min_frequency: int = 1,
        max_frequency: int = 15000,
        lat: float | None = None,
        lon: float | None = None,
        week: int | None = None,
        locale: str = "en_us",
        top_n: int | None = None,
        merge_enabled: bool = False,
        merge_max_gap: float = 0.0,
        merge_keep_only: bool = False,
        model_run_id: int | None = None,
) -> dict[str, Any]:
    """BirdNET analysis task. Executed by ARQ Worker in background."""
    cancellation_token = ctx.get("cancellation_token")

    def work(session: Session, queue: Queue) -> dict[str, Any]:
        items = media_items
        if not items:
            items = [{
                "media_id": media_id,
                "audio_path": audio_path,
                "lat": lat,
                "lon": lon,
                "week": week,
                "min_frequency": min_frequency,
                "max_frequency": max_frequency,
            }]

        if not isinstance(queue.total, int) or queue.total <= 0:
            queue.total = len(items)
        if not isinstance(queue.completed, int):
            queue.completed = 0

        total_detection_count = 0
        total_annotation_count = 0
        all_unmatched_species: list[str] = []
        total_unmatched_count = 0
        last_result: dict[str, Any] = {}

        for item in items:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            item_audio_path = item.get("audio_path") or audio_path
            item_media_id = item.get("media_id")
            item_lat = item.get("lat", lat)
            item_lon = item.get("lon", lon)
            item_week = item.get("week", week)
            item_min_freq = item.get("min_frequency", min_frequency)
            item_max_freq = item.get("max_frequency", max_frequency)

            if item_media_id:
                res = analysis_service.analyze_and_store_birdnet(
                    session=session,
                    audio_path=Path(item_audio_path),
                    media_id=item_media_id,
                    creator_id=queue.user_id,
                    min_confidence=min_confidence,
                    overlap=overlap,
                    sensitivity=sensitivity,
                    sf_thresh=sf_thresh,
                    min_frequency=item_min_freq,
                    max_frequency=item_max_freq,
                    lat=item_lat,
                    lon=item_lon,
                    week=item_week,
                    locale=locale,
                    top_n=top_n,
                    model_run_id=model_run_id,
                    cancellation_token=cancellation_token,
                    commit=False,
                )
                if cancellation_token is not None:
                    cancellation_token.raise_if_cancelled()
                if merge_enabled and res.get("annotation_count", 0) > 0:
                    creator_type = f"BirdNET-Analyzer {analysis_service.birdnet.version}"
                    merge_count = analysis_service.merge_annotations(
                        session=session,
                        media_id=item_media_id,
                        creator_type=creator_type,
                        max_gap=merge_max_gap,
                        keep_merged_only=merge_keep_only,
                        annotation_ids=res.get("annotation_ids"),
                        commit=False,
                    )
                    _update_annotation_count_after_merge(
                        res,
                        merge_count,
                        keep_merged_only=merge_keep_only,
                    )
            else:
                detections = analysis_service.birdnet.analyze(
                    Path(item_audio_path),
                    min_confidence=min_confidence,
                    overlap=overlap,
                    sensitivity=sensitivity,
                    sf_thresh=sf_thresh,
                    lat=item_lat,
                    lon=item_lon,
                    week=item_week,
                    min_frequency=item_min_freq,
                    max_frequency=item_max_freq,
                    locale=locale,
                    top_n=top_n,
                    cancellation_token=cancellation_token,
                )
                res = {
                    "detection_count": len(detections),
                    "annotation_count": 0,
                    "analysis_message_model": f"BirdNET v{analysis_service.birdnet.version}",
                }

            total_detection_count += int(res.get("detection_count") or 0)
            total_annotation_count += int(res.get("annotation_count") or 0)
            total_unmatched_count += int(res.get("unmatched_species_count") or 0)
            for sp in res.get("unmatched_species") or []:
                if sp and sp not in all_unmatched_species:
                    all_unmatched_species.append(str(sp))

            last_result = res
            queue.completed = min(queue.completed + 1, queue.total)
            session.commit()

        if len(items) == 1:
            return last_result

        return {
            "detection_count": total_detection_count,
            "annotation_count": total_annotation_count,
            "unmatched_species": all_unmatched_species,
            "unmatched_species_count": total_unmatched_count,
            "analysis_message_model": f"BirdNET v{analysis_service.birdnet.version}",
            "recordings_count": len(items),
        }

    return await _run_with_queue("BirdNET", queue_id, work, cancellation_token, model_run_id=model_run_id)


async def analyze_batdetect(
        ctx: dict[str, Any],
        queue_id: int,
        audio_path: str = "",
        media_id: int | None = None,
        media_items: list[dict[str, Any]] | None = None,
        detection_threshold: float = 0.3,
        chunk_size: float = 2.0,
        merge_enabled: bool = False,
        merge_max_gap: float = 0.0,
        merge_keep_only: bool = False,
        max_duration: float | None = None,
        model_run_id: int | None = None,
) -> dict[str, Any]:
    """Batdetect2 analysis task. Executed by ARQ Worker in background."""
    cancellation_token = ctx.get("cancellation_token")

    def work(session: Session, queue: Queue) -> dict[str, Any]:
        items = media_items
        if not items:
            items = [{
                "media_id": media_id,
                "audio_path": audio_path,
                "max_duration": max_duration,
            }]

        if not isinstance(queue.total, int) or queue.total <= 0:
            queue.total = len(items)
        if not isinstance(queue.completed, int):
            queue.completed = 0

        total_detection_count = 0
        total_annotation_count = 0
        all_unmatched_species: list[str] = []
        total_unmatched_count = 0
        last_result: dict[str, Any] = {}

        for item in items:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            item_audio_path = item.get("audio_path") or audio_path
            item_media_id = item.get("media_id") or media_id
            item_max_duration = item.get("max_duration", max_duration)

            res = analysis_service.analyze_and_store_batdetect(
                session=session,
                audio_path=Path(item_audio_path),
                media_id=item_media_id,
                creator_id=queue.user_id,
                detection_threshold=detection_threshold,
                chunk_size=chunk_size,
                model_run_id=model_run_id,
                cancellation_token=cancellation_token,
                commit=False,
                max_duration=item_max_duration,
            )
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            if merge_enabled and res.get("annotation_count", 0) > 0:
                creator_type = f"batdetect2 {analysis_service.batdetect.version}"
                merge_count = analysis_service.merge_annotations(
                    session=session,
                    media_id=item_media_id,
                    creator_type=creator_type,
                    max_gap=merge_max_gap,
                    keep_merged_only=merge_keep_only,
                    annotation_ids=res.get("annotation_ids"),
                    commit=False,
                )
                _update_annotation_count_after_merge(
                    res,
                    merge_count,
                    keep_merged_only=merge_keep_only,
                )

            total_detection_count += int(res.get("detection_count") or 0)
            total_annotation_count += int(res.get("annotation_count") or 0)
            total_unmatched_count += int(res.get("unmatched_species_count") or 0)
            for sp in res.get("unmatched_species") or []:
                if sp and sp not in all_unmatched_species:
                    all_unmatched_species.append(str(sp))

            last_result = res
            queue.completed = min(queue.completed + 1, queue.total)
            session.commit()

        if len(items) == 1:
            return last_result

        return {
            "detection_count": total_detection_count,
            "annotation_count": total_annotation_count,
            "unmatched_species": all_unmatched_species,
            "unmatched_species_count": total_unmatched_count,
            "analysis_message_model": f"batdetect2 {analysis_service.batdetect.version}",
            "recordings_count": len(items),
        }

    return await _run_with_queue("batdetect2", queue_id, work, cancellation_token, model_run_id=model_run_id)


async def analyze_insects(
        ctx: dict[str, Any],
        queue_id: int,
        audio_path: str = "",
        media_id: int | None = None,
        media_items: list[dict[str, Any]] | None = None,
        window_size: float = 4.0,
        stride_length: float = 4.0,
        max_freq: int = 48000,
        merge_enabled: bool = False,
        merge_max_gap: float = 0.0,
        merge_keep_only: bool = False,
        model_run_id: int | None = None,
) -> dict[str, Any]:
    """insects-base-cnn10-96k-t analysis task. Executed by ARQ Worker in background."""
    cancellation_token = ctx.get("cancellation_token")

    def work(session: Session, queue: Queue) -> dict[str, Any]:
        items = media_items
        if not items:
            items = [{
                "media_id": media_id,
                "audio_path": audio_path,
                "max_freq": max_freq,
            }]

        if not isinstance(queue.total, int) or queue.total <= 0:
            queue.total = len(items)
        if not isinstance(queue.completed, int):
            queue.completed = 0

        total_detection_count = 0
        total_annotation_count = 0
        all_unmatched_species: list[str] = []
        total_unmatched_count = 0
        last_result: dict[str, Any] = {}

        for item in items:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            item_audio_path = item.get("audio_path") or audio_path
            item_media_id = item.get("media_id") or media_id
            item_max_freq = item.get("max_freq", max_freq)

            res = analysis_service.analyze_and_store_insects(
                session=session,
                audio_path=Path(item_audio_path),
                media_id=item_media_id,
                creator_id=queue.user_id,
                window_size=window_size,
                stride_length=stride_length,
                max_freq=item_max_freq,
                model_run_id=model_run_id,
                cancellation_token=cancellation_token,
                commit=False,
            )
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            if merge_enabled and res.get("annotation_count", 0) > 0:
                creator_type = "insects-base-cnn10-96k-t"
                merge_count = analysis_service.merge_annotations(
                    session=session,
                    media_id=item_media_id,
                    creator_type=creator_type,
                    max_gap=merge_max_gap,
                    keep_merged_only=merge_keep_only,
                    annotation_ids=res.get("annotation_ids"),
                    commit=False,
                )
                _update_annotation_count_after_merge(
                    res,
                    merge_count,
                    keep_merged_only=merge_keep_only,
                )

            total_detection_count += int(res.get("detection_count") or 0)
            total_annotation_count += int(res.get("annotation_count") or 0)
            total_unmatched_count += int(res.get("unmatched_species_count") or 0)
            for sp in res.get("unmatched_species") or []:
                if sp and sp not in all_unmatched_species:
                    all_unmatched_species.append(str(sp))

            last_result = res
            queue.completed = min(queue.completed + 1, queue.total)
            session.commit()

        if len(items) == 1:
            return last_result

        return {
            "detection_count": total_detection_count,
            "annotation_count": total_annotation_count,
            "unmatched_species": all_unmatched_species,
            "unmatched_species_count": total_unmatched_count,
            "analysis_message_model": "insects-base-cnn10-96k-t",
            "recordings_count": len(items),
        }

    return await _run_with_queue("insects", queue_id, work, cancellation_token, model_run_id=model_run_id)


async def analyze_acoustic_index(
        ctx: dict[str, Any],
        queue_id: int,
        audio_path: str = "",
        media_id: int | None = None,
        media_items: list[dict[str, Any]] | None = None,
        index_id: int | None = None,
        index_name: str = "",
        params: dict[str, Any] | None = None,
        stored_params: dict[str, Any] | None = None,
        channel: str = "left",
        min_time: str | int | float = 0,
        max_time: str | int | float | None = None,
        min_frequency: str | int | float = 1,
        max_frequency: str | int | float | None = None,
        log_id: int | None = None,
        filter_enabled: bool = False,
        model_run_id: int | None = None,
) -> dict[str, Any]:
    """Generic acoustic index analysis task. Executed by ARQ Worker in background."""
    cancellation_token = ctx.get("cancellation_token")

    def work(session: Session, queue: Queue) -> dict[str, Any]:
        items = media_items
        if not items:
            items = [{
                "media_id": media_id,
                "audio_path": audio_path,
                "channel": channel,
                "min_time": min_time,
                "max_time": max_time,
                "min_frequency": min_frequency,
                "max_frequency": max_frequency,
                "filter_enabled": filter_enabled,
            }]

        if not isinstance(queue.total, int) or queue.total <= 0:
            queue.total = len(items)
        if not isinstance(queue.completed, int):
            queue.completed = 0

        total_stored_count = 0
        last_result: dict[str, Any] = {}

        for item in items:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            item_audio_path = item.get("audio_path") or audio_path
            item_media_id = item.get("media_id") or media_id
            item_channel = item.get("channel", channel)
            item_min_time = item.get("min_time", min_time)
            item_max_time = item.get("max_time", max_time)
            item_min_freq = item.get("min_frequency", min_frequency)
            item_max_freq = item.get("max_frequency", max_frequency)
            item_filter = item.get("filter_enabled", filter_enabled)

            if index_id is None:
                if index_name == "roi_detector":
                    if item_media_id is None:
                        raise ValueError("media_id is required for ROI detection")
                    res = analysis_service.analyze_and_store_roi_detector(
                        session=session,
                        audio_path=Path(item_audio_path),
                        media_id=int(item_media_id),
                        user_id=queue.user_id,
                        params=params or {},
                        channel=item_channel,
                        min_time=0.0 if item_min_time is None else float(item_min_time),
                        max_time=None if item_max_time is None else float(item_max_time),
                        model_run_id=model_run_id,
                        cancellation_token=cancellation_token,
                        commit=False,
                    )
                else:
                    if item_max_time is None or item_max_freq is None:
                        raise ValueError("max_time and max_frequency are required for acoustic analysis")
                    res = analysis_service.analyze_acoustic_selection(
                        session=session,
                        audio_path=Path(item_audio_path),
                        media_id=item_media_id,
                        user_id=queue.user_id,
                        analysis_type=index_name,
                        params=params or {},
                        channel=item_channel,
                        min_time=float(item_min_time),
                        max_time=float(item_max_time),
                        min_frequency=float(item_min_freq),
                        max_frequency=float(item_max_freq),
                        filter_enabled=item_filter,
                        model_run_id=model_run_id,
                        cancellation_token=cancellation_token,
                        commit=False,
                    )
            else:
                res = analysis_service.analyze_and_store_acoustic_index(
                    session=session,
                    audio_path=Path(item_audio_path),
                    media_id=item_media_id,
                    user_id=queue.user_id,
                    index_type_name=index_name,
                    index_id=index_id,
                    params=params,
                    stored_params=stored_params,
                    channel=item_channel,
                    min_time=item_min_time,
                    max_time=item_max_time,
                    min_frequency=item_min_freq,
                    max_frequency=item_max_freq,
                    log_id=log_id,
                    filter_enabled=item_filter,
                    cancellation_token=cancellation_token,
                    commit=False,
                )

            total_stored_count += int(res.get("stored_count") or 0)
            last_result = res
            queue.completed = min(queue.completed + 1, queue.total)
            session.commit()

        if len(items) == 1:
            return last_result

        if index_name == "roi_detector":
            completion_message = (
                f"ROI detector processed {len(items)} recordings, found and inserted "
                f"{total_stored_count} detections as annotations."
                if total_stored_count
                else f"ROI detector processed {len(items)} recordings. No ROI detections found."
            )
            return {
                "stored_count": total_stored_count,
                "detection_count": total_stored_count,
                "completion_message": completion_message,
                "recordings_count": len(items),
            }

        return {
            "stored_count": total_stored_count,
            "completion_message": f"{index_name} processed {len(items)} recordings.",
            "recordings_count": len(items),
        }

    return await _run_with_queue(index_name, queue_id, work, cancellation_token, model_run_id=model_run_id)
