"""Populate missing audio file metadata without modifying stored audio files."""

from __future__ import annotations

import argparse
import multiprocessing as mp
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO

# Ensure backend root is in sys.path for app module imports
backend_dir = str(Path(__file__).resolve().parents[1])
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from sqlalchemy import func
from sqlmodel import Session, select

from app.audio_metadata import (
    build_audio_file_metadata,
    extract_audio_tags,
    optimal_worker_count,
    probe_audio,
)
from app.core.db import engine
from app.media_paths import resolve_existing_audio_media_path
from app.models import AudioSetting, Media, MediaCollection


def format_duration(seconds: float) -> str:
    total = max(0, round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02}:{minutes:02}:{secs:02}"
    return f"{minutes:02}:{secs:02}"


class ProgressReporter:
    """Report periodic progress for long-running metadata backfill stages."""

    def __init__(
        self,
        label: str,
        total: int,
        stream: TextIO,
        clock: Callable[[], float] = time.monotonic,
        *,
        percent_step: int = 5,
        interval_seconds: float = 30.0,
        tty_interval_seconds: float = 1.0,
    ) -> None:
        self.label = label
        self.total = total
        self.stream = stream
        self.clock = clock
        self.percent_step = percent_step
        self.interval_seconds = interval_seconds
        self.tty_interval_seconds = tty_interval_seconds
        self.started_at = clock()
        self.last_report_at = self.started_at
        self.last_percent = -1
        self.completed = 0
        self.interactive = bool(getattr(stream, "isatty", lambda: False)())
        self._finished = False

    def advance(self, *, details: str = "") -> None:
        self.completed += 1
        if self.completed >= self.total:
            return
        now = self.clock()
        percent = 100 if self.total == 0 else int(self.completed * 100 / self.total)
        should_report = self.interactive and (now - self.last_report_at >= self.tty_interval_seconds)
        should_report = should_report or (
            not self.interactive
            and (
                percent >= self.last_percent + self.percent_step
                or now - self.last_report_at >= self.interval_seconds
            )
        )
        if should_report:
            self.report(now, final=False, details=details)

    def finish(self, *, details: str = "") -> None:
        if self._finished:
            return
        self._finished = True
        self.report(self.clock(), final=True, details=details)

    def report(self, now: float, *, final: bool, details: str = "") -> None:
        elapsed = max(now - self.started_at, 0.001)
        percent = 100.0 if self.total == 0 else min(100.0, self.completed * 100.0 / self.total)
        rate = self.completed / elapsed
        remaining = 0.0 if rate == 0 else max(self.total - self.completed, 0) / rate
        extra = f", {details}" if details else ""
        line = (
            f"{self.label}: {self.completed}/{self.total} ({percent:.1f}%), "
            f"{rate:.1f}/s{extra}, elapsed {format_duration(elapsed)}, ETA {format_duration(remaining)}"
        )
        if self.interactive and not final:
            print(f"\r{line}", end="", file=self.stream, flush=True)
        else:
            prefix = "\r" if self.interactive and self.last_percent >= 0 else ""
            print(f"{prefix}{line}", file=self.stream, flush=True)
        self.last_report_at = now
        self.last_percent = int(percent)


def _probe_and_extract_tags(path_str: str, filename: str) -> tuple[dict[str, Any] | None, list[str]]:
    path = Path(path_str)
    try:
        stored = probe_audio(path)
        tags, warnings = extract_audio_tags(path)
        warnings.append("Source file details are unavailable for this existing recording")
        file_metadata = build_audio_file_metadata(
            source_filename=filename,
            target_filename=filename,
            source_probe=stored,
            stored_probe=stored,
            tags=tags,
            warnings=warnings,
        )
        return file_metadata, warnings
    except Exception:
        return None, []


def _probe_task(task: tuple[int, str, str]) -> tuple[int, dict[str, Any] | None, list[str]]:
    setting_id, path_str, filename = task
    file_metadata, warnings = _probe_and_extract_tags(path_str, filename)
    return setting_id, file_metadata, warnings


def backfill_metadata(
    batch_size: int = 500,
    *,
    stream: TextIO | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Counter[str]:
    """Extract current file facts in parallel batches while reporting progress."""
    out = stream if stream is not None else sys.stdout
    counts: Counter[str] = Counter()
    worker_count = optimal_worker_count()

    print("Querying audio recordings missing file metadata...", file=out, flush=True)
    with Session(engine) as session:
        # Fetch targets: (media_id, audio_setting_id, directory, filename, collection_id)
        stmt = (
            select(
                Media.media_id,
                Media.audio_setting_id,
                Media.directory,
                Media.filename,
                func.coalesce(Media.storage_collection_id, MediaCollection.collection_id),
            )
            .join(AudioSetting, AudioSetting.audio_setting_id == Media.audio_setting_id)
            .join(MediaCollection, MediaCollection.media_id == Media.media_id, isouter=True)
            .where(
                Media.media_type == "audio",
                Media.is_metadata.is_(False),
                AudioSetting.file_metadata.is_(None),
            )
        )
        rows = session.exec(stmt).all()
        if not rows:
            print("No audio recordings require metadata backfill.", file=out, flush=True)
            return counts

        # Deduplicate rows when a media record is linked to multiple collections.
        unique_rows: list[tuple[Any, int, Any, str, Any]] = []
        seen_setting_ids: set[int] = set()
        for row in rows:
            media_id, audio_setting_id, directory, filename, collection_id = row
            if not filename or not audio_setting_id or audio_setting_id in seen_setting_ids:
                continue
            seen_setting_ids.add(audio_setting_id)
            unique_rows.append((media_id, audio_setting_id, directory, filename, collection_id))

        if not unique_rows:
            print("No valid audio recordings require metadata backfill.", file=out, flush=True)
            return counts

        print(
            f"Resolving audio paths for {len(unique_rows)} recording(s)...",
            file=out,
            flush=True,
        )
        resolve_reporter = ProgressReporter(
            "Resolving audio paths",
            len(unique_rows),
            out,
            clock,
        )
        items_to_process: list[tuple[int, str, str]] = []  # (audio_setting_id, path_str, filename)
        for _, audio_setting_id, directory, filename, collection_id in unique_rows:
            path = resolve_existing_audio_media_path(collection_id or "", directory or "", filename)
            if path is None or not path.exists():
                counts["missing"] += 1
            else:
                items_to_process.append((audio_setting_id, str(path), filename))
            resolve_reporter.advance(
                details=f"found={len(items_to_process)}, missing={counts['missing']}"
            )
        resolve_reporter.finish(
            details=f"found={len(items_to_process)}, missing={counts['missing']}"
        )

        if not items_to_process:
            print(
                f"No existing audio files found to backfill (missing={counts['missing']}).",
                file=out,
                flush=True,
            )
            return counts

        print(
            f"Backfilling audio metadata for {len(items_to_process)} file(s) "
            f"using {worker_count} worker(s) (batch_size={batch_size})...",
            file=out,
            flush=True,
        )
        backfill_reporter = ProgressReporter(
            "Backfilling audio metadata",
            len(items_to_process),
            out,
            clock,
        )

        # Process worker tasks
        pending_updates: list[tuple[int, dict[str, Any]]] = []

        def _apply_result(setting_id: int, file_meta: dict[str, Any] | None) -> None:
            if file_meta is not None:
                pending_updates.append((setting_id, file_meta))
                counts["success"] += 1
                if not file_meta.get("tags"):
                    counts["no_tags"] += 1
            else:
                counts["parse_failed"] += 1

        def _flush_batch() -> None:
            if not pending_updates:
                return
            for s_id, meta in pending_updates:
                setting = session.get(AudioSetting, s_id)
                if setting:
                    setting.file_metadata = meta
                    session.add(setting)
            session.commit()
            pending_updates.clear()

        def _progress_details() -> str:
            return f"success={counts['success']}, failed={counts['parse_failed']}"

        if worker_count <= 1:
            for s_id, p_str, fname in items_to_process:
                meta, _ = _probe_and_extract_tags(p_str, fname)
                _apply_result(s_id, meta)
                if len(pending_updates) >= batch_size:
                    _flush_batch()
                backfill_reporter.advance(details=_progress_details())
        else:
            chunksize = max(1, min(32, len(items_to_process) // (worker_count * 4) or 1))
            with mp.Pool(processes=worker_count) as pool:
                for s_id, meta, _ in pool.imap_unordered(
                    _probe_task,
                    items_to_process,
                    chunksize=chunksize,
                ):
                    _apply_result(s_id, meta)
                    if len(pending_updates) >= batch_size:
                        _flush_batch()
                    backfill_reporter.advance(details=_progress_details())

        _flush_batch()
        backfill_reporter.finish(details=_progress_details())

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill audio file metadata")
    parser.add_argument("--batch-size", type=int, default=500, help="Batch size for commits")
    args = parser.parse_args()

    counts = backfill_metadata(batch_size=args.batch_size)
    print(" ".join(f"{key}={value}" for key, value in sorted(counts.items())), flush=True)


if __name__ == "__main__":
    main()
