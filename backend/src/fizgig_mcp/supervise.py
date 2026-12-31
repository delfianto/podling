"""Compatibility shim forwarding ``fizgig_mcp.supervise`` to ``podling.runtime.supervisor``."""

from podling.runtime.supervisor import CHILD_COMMANDS, main

__all__ = ["CHILD_COMMANDS", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
