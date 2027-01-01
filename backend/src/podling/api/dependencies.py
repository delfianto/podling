"""Dependency container for HTTP gateway route handlers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import httpx2 as httpx

from podling.domains.captioning.service import CaptionJobs
from podling.domains.prep import BatchPrepJobs
from podling.domains.telemetry.collector import TelemetryCollector


@dataclass(frozen=True)
class GatewayDependencies:
    upstream_http: httpx.AsyncClient
    dist_dir: Path
    resolved_dist: Path
    index_file: Path
    catalog_path: Path
    telemetry: TelemetryCollector
    caption_jobs: CaptionJobs | None
    datasets_root: Path | None = None
    prep_jobs: BatchPrepJobs | None = None
