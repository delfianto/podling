"""SQLite repository for batch caption jobs (single writer in the HTTP gateway)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Generator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from .models import CaptionJobError

PREVIEW_LIMIT = 12
SCHEMA_SQL = """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, folder TEXT, preset TEXT, trigger TEXT,
                    status TEXT, stage TEXT, error TEXT, total INTEGER
                );
                CREATE TABLE IF NOT EXISTS images (
                    job TEXT, name TEXT, stamp TEXT, evidence TEXT DEFAULT '[]',
                    draft TEXT, long TEXT, short TEXT, taggy TEXT, error TEXT,
                    PRIMARY KEY (job, name)
                );
            """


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
    ) -> None:
        with self.connect() as database:
            database.execute(
                "INSERT INTO jobs VALUES (?, ?, ?, ?, 'running', 'Starting inference', NULL, ?)",
                (job_id, rel_folder, preset, trigger, len(image_stamps)),
            )
            database.executemany(
                "INSERT INTO images (job, name, stamp) VALUES (?, ?, ?)",
                [(job_id, name, stamp) for name, stamp in image_stamps],
            )

    def get_status(self, job_id: str) -> dict[str, Any]:
        with self.connect() as database:
            row = database.execute(
                "SELECT * FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise CaptionJobError("Caption job not found", 404)
            counts = database.execute(
                "SELECT count(CASE WHEN error IS NULL THEN long END) AS generated, "
                "count(error) AS failed FROM images WHERE job=?",
                (job_id,),
            ).fetchone()
            preview = database.execute(
                "SELECT name, long, short, taggy, error FROM images WHERE job=? "
                "AND (long IS NOT NULL OR error IS NOT NULL) ORDER BY name LIMIT ?",
                (job_id, PREVIEW_LIMIT),
            )
            result = dict(row)
            result["failure"] = result.pop("error")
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

    def record_distill(self, job_id: str, name: str, result: str) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET draft=?, long=? WHERE job=? AND name=?",
                (result, result, job_id, name),
            )

    def record_validated(self, job_id: str, name: str, result: str) -> None:
        with self.connect() as database:
            database.execute(
                "UPDATE images SET long=? WHERE job=? AND name=?",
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
            database.execute(
                "UPDATE jobs SET status=?, error=? WHERE id=?",
                (status, error, job_id),
            )
