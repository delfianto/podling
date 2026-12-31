"""Tie the WebUI gateway and MCP server lifetimes to the container."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from types import FrameType

CHILD_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("-m", "podling.api.app"),
    ("-m", "podling.mcp.server"),
)


def main() -> int:
    children: list[subprocess.Popen[bytes]] = []
    stopping = False

    def stop(_signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    result = 0
    try:
        for args in CHILD_COMMANDS:
            children.append(
                subprocess.Popen([sys.executable, *args], start_new_session=True)
            )
        while not stopping:
            if any(child.poll() is not None for child in children):
                print("Podling process exited; stopping container", flush=True)
                result = 1
                break
            time.sleep(0.25)
    finally:
        for child in children:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGTERM)
        deadline = time.monotonic() + 25
        for child in children:
            try:
                child.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
