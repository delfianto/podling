"""Enforce local-only networking in every Python worker via a site .pth hook.

Loopback/Unix sockets work. Outbound helpers and downloads require an intentional
FIZGIG_OFFLINE=0 deployment change. This is a runtime policy, not a sandbox.
"""

from __future__ import annotations

import ipaddress
import os
import sys
import tomllib
from pathlib import Path


def _config_offline_default() -> bool:
    """Read [server].offline with stdlib only so the .pth hook stays lightweight."""
    explicit = os.environ.get("PODLING_CONFIG", "").strip()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    else:
        xdg_raw = os.environ.get("XDG_CONFIG_HOME", "").strip()
        xdg_base = Path(xdg_raw).expanduser() if xdg_raw else Path.home() / ".config"
        candidates.extend(
            [
                Path.cwd() / "config.toml",
                Path(__file__).resolve().parents[3] / "config.toml",
                xdg_base / "podling" / "config.toml",
            ]
        )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError):
            return True
        server = data.get("server")
        if isinstance(server, dict) and isinstance(server.get("offline"), bool):
            return server["offline"]
        return True
    return True


def local_host(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode()
    if host in {None, "", "localhost"}:
        return True
    try:
        return ipaddress.ip_address(str(host)).is_loopback
    except ValueError:
        return False


def audit(event: str, args: tuple) -> None:
    if event == "socket.getaddrinfo" and not local_host(args[0]):
        raise PermissionError(
            "Fizgig offline mode: outbound network access is disabled; register local assets"
        )
    if event == "socket.connect":
        address = args[1]
        if isinstance(address, tuple) and not local_host(address[0]):
            raise PermissionError(
                "Fizgig offline mode: outbound network access is disabled; register local assets"
            )


def install() -> None:
    env_val = os.environ.get("FIZGIG_OFFLINE")
    if env_val is not None:
        if env_val != "1":
            return
    elif not _config_offline_default():
        return
    for key in (
        "HF_HUB_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "HF_HUB_DISABLE_TELEMETRY",
    ):
        os.environ[key] = "1"
    sys.addaudithook(audit)
