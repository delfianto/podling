"""Compatibility shim re-exporting offline policy from ``podling.runtime.offline``."""

from podling.runtime.offline import audit, install, local_host

__all__ = ["audit", "install", "local_host"]
