"""Compatibility entry point forwarding ``python -m fizgig_local`` to ``podling.runtime.cli``."""

from podling.runtime.cli import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())
