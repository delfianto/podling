"""Owned local llama daemon startup, port conflict check, and bounded cleanup."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx

from .client import check_llama_health


@asynccontextmanager
async def open_llama_session(
    *,
    url: str,
    registry: Path | None,
    runner: str = "llama",
    log_path: Path | None = None,
    startup_timeout: float = 15.0,
    shutdown_timeout: float = 15.0,
) -> AsyncIterator[httpx.AsyncClient]:
    """Open an HTTP client to a remote caption server or an owned local llama daemon."""
    async with httpx.AsyncClient(
        base_url=url, timeout=httpx.Timeout(180, connect=3), trust_env=False
    ) as client:
        if registry is None:
            await check_llama_health(client)
            yield client
            return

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
                async with asyncio.timeout(startup_timeout):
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
                    await asyncio.wait_for(process.wait(), timeout=shutdown_timeout)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
