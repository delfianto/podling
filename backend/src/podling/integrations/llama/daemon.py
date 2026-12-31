"""Owned local llama daemon startup, port conflict check, and bounded cleanup."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx
import yaml

from .client import check_llama_health

DEFAULT_REQUEST_TIMEOUT = 300.0
DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_STARTUP_TIMEOUT = 15.0
DEFAULT_SHUTDOWN_TIMEOUT = 15.0


def _load_registry_timeouts(registry: Path) -> tuple[float, float]:
    """Read optional startup/shutdown timeouts from a ``llama.rs`` daemon registry."""
    startup = DEFAULT_STARTUP_TIMEOUT
    shutdown = DEFAULT_SHUTDOWN_TIMEOUT
    with contextlib.suppress(OSError, ValueError, TypeError, yaml.YAMLError):
        raw = yaml.safe_load(registry.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw_start = raw.get("startup_timeout_seconds")
            if (
                isinstance(raw_start, int | float)
                and not isinstance(raw_start, bool)
                and raw_start > 0
            ):
                startup = float(raw_start)
            raw_stop = raw.get("shutdown_timeout_seconds")
            if (
                isinstance(raw_stop, int | float)
                and not isinstance(raw_stop, bool)
                and raw_stop > 0
            ):
                shutdown = float(raw_stop)
    return startup, shutdown


@asynccontextmanager
async def open_llama_session(
    *,
    url: str,
    registry: Path | None,
    runner: str = "llama",
    log_path: Path | None = None,
    startup_timeout: float | None = None,
    shutdown_timeout: float | None = None,
) -> AsyncGenerator[httpx.AsyncClient]:
    """Open an HTTP client to a remote caption server or an owned local llama daemon."""
    async with httpx.AsyncClient(
        base_url=url,
        timeout=httpx.Timeout(DEFAULT_REQUEST_TIMEOUT, connect=DEFAULT_CONNECT_TIMEOUT),
        trust_env=False,
    ) as client:
        if registry is None:
            await check_llama_health(client)
            yield client
            return

        reg_startup, reg_shutdown = _load_registry_timeouts(registry)
        effective_startup = reg_startup if startup_timeout is None else startup_timeout
        effective_shutdown = (
            reg_shutdown if shutdown_timeout is None else shutdown_timeout
        )

        # The registry is private to Fizgig. Never attach to an existing listener.
        try:
            await client.get("/health")
        except httpx.ConnectError:
            pass
        else:
            raise RuntimeError("The configured caption daemon port is already in use")

        if log_path is None:
            raise ValueError("log_path is required when launching a local llama daemon")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as log:
            process = await asyncio.create_subprocess_exec(
                runner,
                "daemon",
                "--config",
                str(registry),
                stdout=log,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                async with asyncio.timeout(effective_startup):
                    while True:
                        if process.returncode is not None:
                            raise RuntimeError(
                                "llama daemon exited during startup. Check the job log."
                            )
                        try:
                            response = await client.get("/health")
                            if response.is_success:
                                # A conflicting listener can answer before our child reports bind failure.
                                await asyncio.sleep(0.2)
                                if process.returncode is None:
                                    break
                        except httpx.ConnectError:
                            pass
                        await asyncio.sleep(0.1)
                yield client
            finally:
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=effective_shutdown)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
