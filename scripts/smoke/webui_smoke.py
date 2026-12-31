"""Read-only WebUI HTTP/auth smoke probe wrapper calling ``podling.runtime.smoke``."""

from podling.runtime.smoke import main_webui

if __name__ == "__main__":
    main_webui()
