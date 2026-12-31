"""Compatibility shim forwarding ``fizgig_mcp.smoke_test`` to ``podling.runtime.smoke``."""

from podling.runtime.smoke import check_mcp as check
from podling.runtime.smoke import main_mcp as main

__all__ = ["check", "main"]

if __name__ == "__main__":
    main()
