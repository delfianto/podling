"""Compatibility shim forwarding ``tools/smoke.py`` to ``podling.runtime.smoke``."""

from podling.runtime.smoke import check_webui, main_webui

main = main_webui

__all__ = ["check_webui", "main", "main_webui"]

if __name__ == "__main__":
    main()
