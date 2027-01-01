"""SQLite repository for batch caption jobs (single writer in the HTTP gateway)."""

from __future__ import annotations

import contextlib
import json
import math
import sqlite3
from collections.abc import Generator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from .models import CaptionJobError

PREVIEW_LIMIT = 12
_SQL_CHUNK_SIZE = 500
SCHEMA_SQL = """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, folder TEXT, preset TEXT, trigger TEXT,
                    status TEXT, stage TEXT, error TEXT, total INTEGER,
                    stage_index INTEGER DEFAULT 1, stage_count INTEGER DEFAULT 1,
                    stage_done INTEGER DEFAULT 0, stage_total INTEGER DEFAULT 0,
                    batch_size INTEGER DEFAULT 0, parallel_requests INTEGER DEFAULT 2,
                    auto_apply_variant TEXT DEFAULT NULL,
                    batch_index INTEGER DEFAULT 1, batch_count INTEGER DEFAULT 1,
                    written INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS images (
                    job TEXT, name TEXT, stamp TEXT, evidence TEXT DEFAULT '[]',
                    draft TEXT, long TEXT, short TEXT, taggy TEXT, error TEXT,
                    validated INTEGER DEFAULT 0, completed INTEGER DEFAULT 0,
                    PRIMARY KEY (job, name)
                );
            """
_JOB_MIGRATIONS = (
    ("stage_index", "INTEGER DEFAULT 1"),
    ("stage_count", "INTEGER DEFAULT 1"),
    ("stage_done", "INTEGER DEFAULT 0"),
    ("stage_total", "INTEGER DEFAULT 0"),
    ("batch_size", "INTEGER DEFAULT 0"),
    ("parallel_requests", "INTEGER DEFAULT 2"),
    ("auto_apply_variant", "TEXT DEFAULT NULL"),
    ("batch_index", "INTEGER DEFAULT 1"),
    ("batch_count", "INTEGER DEFAULT 1"),
    ("written", "INTEGER DEFAULT 0"),
    ("skipped", "INTEGER DEFAULT 0"),
)
_IMAGE_MIGRATIONS = (
    ("validated", "INTEGER DEFAULT 0"),
    ("completed", "INTEGER DEFAULT 0"),
)


def _chunks(items: Sequence[str], size: int = _SQL_CHUNK_SIZE) -> list[Sequence[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


class CaptionRepository:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir

    @contextlib.contextmanager
    def connect(self) -> Generator[sqlite3.Connection]:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with (
            closing(sqlite3.connect(self.state_dir / "jobs.sqlite3")) as database,
            database,
        ):
            database.row_factory = sqlite3.Row
            database.executescript(SCHEMA_SQL)
            existing_job_cols = {
                row["name"]
                for row in database.execute("PRAGMA table_info(jobs)").fetchall()
            }
            for col_name, col_def in _JOB_MIGRATIONS:
                if col_name not in existing_job_cols:
                    database.execute(
                        f"ALTER TABLE jobs ADD COLUMN {col_name} {col_def}"
                    )
            existing_image_cols = {
                row["name"]
                for row in database.execute("PRAGMA table_info(images)").fetchall()
            }
            for col_name, col_def in _IMAGE_MIGRATIONS:
                if col_name not in existing_image_cols:
                    database.execute(
                        f"ALTER TABLE images ADD COLUMN {col_name} {col_def}"
                    )
            yield database

    def recover_interrupted(self) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET status='interrupted', error='Caption server restarted' "
                "WHERE status='running'"
            )

    def create_job(
        self,
        job_id: str,
        rel_folder: str,
        preset: str,
        trigger: str,
        image_stamps: Sequence[tuple[str, str]],
        *,
        batch_size: int = 0,
        parallel_requests: int = 2,
        auto_apply_variant: str | None = None,
    ) -> None:
        total = len(image_stamps)
        chunk = batch_size if batch_size > 0 else max(1, total)
        batch_count = max(1, math.ceil(total / chunk)) if total > 0 else 1
        with self.connect() as database:
            database.execute(
                "INSERT INTO jobs (id, folder, preset, trigger, status, stage, error, total, "
                "stage_index, stage_count, stage_done, stage_total, "
                "batch_size, parallel_requests, auto_apply_variant, batch_index, batch_count, written, skipped) "
                "VALUES (?, ?, ?, ?, 'running', 'Starting inference', NULL, ?, 1, 1, 0, ?, "
                "?, ?, ?, 1, ?, 0, 0)",
                (
                    job_id,
                    rel_folder,
                    preset,
                    trigger,
                    total,
                    min(chunk, total),
                    batch_size,
                    parallel_requests,
                    auto_apply_variant,
                    batch_count,
                ),
            )
            database.executemany(
                "INSERT INTO images (job, name, stamp) VALUES (?, ?, ?)",
                [(job_id, name, stamp) for name, stamp in image_stamps],
            )

    def get_job_row(self, job_id: str) -> dict[str, Any]:
        with self.connect() as database:
            row = database.execute(
                "SELECT * FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise CaptionJobError("Caption job not found", 404)
            return dict(row)

    def get_status(self, job_id: str) -> dict[str, Any]:
        with self.connect() as database:
            row = database.execute(
                "SELECT * FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise CaptionJobError("Caption job not found", 404)
            counts = database.execute(
                "SELECT count(CASE WHEN error IS NULL THEN long END) AS generated, "
                "count(error) AS failed, "
                "count(CASE WHEN error IS NULL AND completed = 1 THEN 1 END) AS completed "
                "FROM images WHERE job=?",
                (job_id,),
            ).fetchone()
            preview = database.execute(
                "SELECT name, long, short, taggy, error FROM images WHERE job=? "
                "AND (long IS NOT NULL OR error IS NOT NULL) ORDER BY name LIMIT ?",
                (job_id, PREVIEW_LIMIT),
            )
            result = dict(row)
            result["failure"] = result.pop("error")
            result["stage_index"] = int(result.get("stage_index") or 1)
            result["stage_count"] = int(result.get("stage_count") or 1)
            result["stage_done"] = int(result.get("stage_done") or 0)
            result["stage_total"] = int(result.get("stage_total") or 0)
            result["batch_size"] = int(result.get("batch_size") or 0)
            result["parallel_requests"] = int(result.get("parallel_requests") or 2)
            result["auto_apply_variant"] = result.get("auto_apply_variant")
            result["batch_index"] = int(result.get("batch_index") or 1)
            result["batch_count"] = int(result.get("batch_count") or 1)
            result["written"] = int(result.get("written") or 0)
            result["skipped"] = int(result.get("skipped") or 0)
            return {
                **result,
                **dict(counts),
                "preview": [dict(item) for item in preview],
            }

    def get_latest_for_folder(self, rel_folder: str) -> dict[str, Any] | None:
        with self.connect() as database:
            row = database.execute(
                "SELECT id FROM jobs WHERE folder=? ORDER BY rowid DESC LIMIT 1",
                (rel_folder,),
            ).fetchone()
        return self.get_status(row["id"]) if row else None

    def prepare_for_resume(
        self,
        job_id: str,
        *,
        parallel_requests: int | None = None,
        auto_apply_variant: str | None = None,
    ) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET error=NULL WHERE job=? AND completed=0 AND error IS NOT NULL",
                (job_id,),
            )
            if auto_apply_variant is not None:
                database.execute(
                    "UPDATE jobs SET status='running', error=NULL, stage='Resuming inference', "
                    "parallel_requests=COALESCE(?, parallel_requests), auto_apply_variant=? WHERE id=?",
                    (parallel_requests, auto_apply_variant, job_id),
                )
            else:
                database.execute(
                    "UPDATE jobs SET status='running', error=NULL, stage='Resuming inference', "
                    "parallel_requests=COALESCE(?, parallel_requests) WHERE id=?",
                    (parallel_requests, job_id),
                )

    def set_stage_and_list_pending(
        self, job_id: str, stage_label: str
    ) -> list[sqlite3.Row]:
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET stage=? WHERE id=?", (stage_label, job_id)
            )
            return database.execute(
                "SELECT * FROM images WHERE job=? AND error IS NULL ORDER BY name",
                (job_id,),
            ).fetchall()

    def set_stage_meta(
        self,
        job_id: str,
        stage_index: int,
        stage_count: int,
        stage_total: int,
    ) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET stage_index=?, stage_count=?, stage_done=0, stage_total=? WHERE id=?",
                (stage_index, stage_count, stage_total, job_id),
            )

    def set_batch_stage(
        self,
        job_id: str,
        stage_label: str,
        *,
        batch_index: int,
        batch_count: int,
        stage_index: int,
        stage_count: int,
        stage_done: int,
        stage_total: int,
    ) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET stage=?, batch_index=?, batch_count=?, "
                "stage_index=?, stage_count=?, stage_done=?, stage_total=? WHERE id=?",
                (
                    stage_label,
                    batch_index,
                    batch_count,
                    stage_index,
                    stage_count,
                    stage_done,
                    stage_total,
                    job_id,
                ),
            )

    def increment_stage_done(self, job_id: str, amount: int = 1) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET stage_done=MIN(stage_total, stage_done + ?) WHERE id=?",
                (amount, job_id),
            )

    def list_job_image_rows(self, job_id: str) -> list[sqlite3.Row]:
        with self.connect() as database:
            return database.execute(
                "SELECT * FROM images WHERE job=? ORDER BY name",
                (job_id,),
            ).fetchall()

    def get_image_row(self, job_id: str, name: str) -> sqlite3.Row | None:
        with self.connect() as database:
            return database.execute(
                "SELECT * FROM images WHERE job=? AND name=?",
                (job_id, name),
            ).fetchone()

    def get_batch_rows(self, job_id: str, names: Sequence[str]) -> list[sqlite3.Row]:
        if not names:
            return []
        rows: list[sqlite3.Row] = []
        with self.connect() as database:
            for chunk in _chunks(names):
                placeholders = ",".join("?" for _ in chunk)
                rows.extend(
                    database.execute(
                        f"SELECT * FROM images WHERE job=? AND name IN ({placeholders}) ORDER BY name",
                        (job_id, *chunk),
                    ).fetchall()
                )
        rows.sort(key=lambda r: r["name"])
        return rows

    def mark_batch_completed(self, job_id: str, names: Sequence[str]) -> list[str]:
        if not names:
            return []
        completed_names: list[str] = []
        with self.connect() as database:
            for chunk in _chunks(names):
                placeholders = ",".join("?" for _ in chunk)
                rows = database.execute(
                    f"SELECT name FROM images WHERE job=? AND name IN ({placeholders}) "
                    "AND error IS NULL AND long IS NOT NULL AND completed=0 ORDER BY name",
                    (job_id, *chunk),
                ).fetchall()
                if rows:
                    found = [str(row["name"]) for row in rows]
                    update_placeholders = ",".join("?" for _ in found)
                    database.execute(
                        f"UPDATE images SET completed=1 WHERE job=? AND name IN ({update_placeholders})",
                        (job_id, *found),
                    )
                    completed_names.extend(found)
        return completed_names

    def add_published_counts(self, job_id: str, written: int, skipped: int) -> None:
        if written == 0 and skipped == 0:
            return
        with self.connect() as database:
            database.execute(
                "UPDATE jobs SET written = COALESCE(written, 0) + ?, "
                "skipped = COALESCE(skipped, 0) + ? WHERE id=?",
                (written, skipped, job_id),
            )

    def list_job_images(
        self,
        job_id: str,
        *,
        filter_mode: str = "all",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        safe_limit = max(1, min(200, limit))
        safe_offset = max(0, offset)
        where_clause = "WHERE job=?"
        order_clause = "ORDER BY name"
        if filter_mode == "failed":
            where_clause += " AND error IS NOT NULL"
        elif filter_mode == "latest":
            where_clause += " AND (long IS NOT NULL OR draft IS NOT NULL OR evidence != '[]' OR error IS NOT NULL)"
            order_clause = "ORDER BY rowid DESC"
        with self.connect() as database:
            exists = database.execute(
                "SELECT 1 FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if exists is None:
                raise CaptionJobError("Caption job not found", 404)
            total = int(
                database.execute(
                    f"SELECT count(*) FROM images {where_clause}", (job_id,)
                ).fetchone()[0]
            )
            rows = database.execute(
                f"SELECT name, evidence, draft, long, short, taggy, error "
                f"FROM images {where_clause} {order_clause} LIMIT ? OFFSET ?",
                (job_id, safe_limit, safe_offset),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            try:
                parsed_ev = json.loads(row["evidence"])
                evidence = (
                    [item for item in parsed_ev if isinstance(item, str)]
                    if isinstance(parsed_ev, list)
                    else []
                )
            except (TypeError, ValueError):
                evidence = []
            items.append(
                {
                    "name": row["name"],
                    "evidence": evidence,
                    "draft": row["draft"],
                    "long": row["long"],
                    "short": row["short"],
                    "taggy": row["taggy"],
                    "error": row["error"],
                }
            )
        return {
            "job_id": job_id,
            "filter": filter_mode,
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "items": items,
        }

    def list_succeeded_images(self, job_id: str) -> list[sqlite3.Row]:
        with self.connect() as database:
            return database.execute(
                "SELECT * FROM images WHERE job=? AND error IS NULL ORDER BY name",
                (job_id,),
            ).fetchall()

    def record_witness(self, job_id: str, name: str, evidence: list[str]) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET evidence=?, long=? WHERE job=? AND name=?",
                (json.dumps(evidence), evidence[0], job_id, name),
            )

    def record_witness_slot(
        self,
        job_id: str,
        name: str,
        witness_idx: int,
        witness_count: int,
        text: str,
    ) -> bool:
        with self.connect() as database:
            row = database.execute(
                "SELECT evidence, long FROM images WHERE job=? AND name=?",
                (job_id, name),
            ).fetchone()
            if row is None:
                return False
            slots: list[str | None] = [None] * witness_count
            try:
                parsed = json.loads(row["evidence"])
            except (TypeError, ValueError):
                parsed = []
            if isinstance(parsed, list):
                for idx in range(min(len(parsed), witness_count)):
                    item = parsed[idx]
                    if isinstance(item, str):
                        slots[idx] = item
            slots[witness_idx] = text
            lead = (
                slots[0]
                if isinstance(slots[0], str) and slots[0]
                else next(
                    (item for item in slots if isinstance(item, str) and item), text
                )
            )
            new_long = lead if row["long"] is None or witness_idx == 0 else row["long"]
            database.execute(
                "UPDATE images SET evidence=?, long=? WHERE job=? AND name=?",
                (json.dumps(slots), new_long, job_id, name),
            )
            return all(isinstance(item, str) and bool(item) for item in slots)

    def record_distill(self, job_id: str, name: str, result: str) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET draft=?, long=? WHERE job=? AND name=?",
                (result, result, job_id, name),
            )

    def record_validated(self, job_id: str, name: str, result: str) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET long=?, validated=1 WHERE job=? AND name=?",
                (result, job_id, name),
            )

    def record_tagger(
        self, job_id: str, name: str, tags_text: str, *, set_long_if_empty: bool
    ) -> None:
        with self.connect() as database:
            if set_long_if_empty:
                database.execute(
                    "UPDATE images SET taggy=?, long=COALESCE(long, ?) WHERE job=? AND name=?",
                    (tags_text, tags_text, job_id, name),
                )
            else:
                database.execute(
                    "UPDATE images SET taggy=? WHERE job=? AND name=?",
                    (tags_text, job_id, name),
                )

    def record_formatted(
        self,
        job_id: str,
        name: str,
        short: str,
        taggy: str,
        *,
        preserve_existing_taggy: bool = False,
    ) -> None:
        with self.connect() as database:
            if preserve_existing_taggy:
                database.execute(
                    "UPDATE images SET short=?, taggy=COALESCE(taggy, ?) WHERE job=? AND name=?",
                    (short, taggy, job_id, name),
                )
            else:
                database.execute(
                    "UPDATE images SET short=?, taggy=? WHERE job=? AND name=?",
                    (short, taggy, job_id, name),
                )

    def record_image_error(self, job_id: str, name: str, error: str) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET error=? WHERE job=? AND name=?",
                (error, job_id, name),
            )

    def finish_job(self, job_id: str, status: str, error: str | None = None) -> None:
        with self.connect() as database:
            if status == "complete":
                database.execute(
                    "UPDATE images SET completed=1 WHERE job=? AND error IS NULL AND long IS NOT NULL",
                    (job_id,),
                )
            database.execute(
                "UPDATE jobs SET status=?, error=? WHERE id=?",
                (status, error, job_id),
            )
