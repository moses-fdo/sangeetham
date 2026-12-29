"""
Level 2 Standalone Native Desktop Launcher for Sangeetham.
- Starts FastAPI/Uvicorn in a background thread.
- Stores mutable SQLite data safely next to Sangeetham.exe (`data/sangeetham.db`).
- Opens `/operator` inside a native Windows Edge WebView2 window (no browser tabs/URL bar).
- Automatically detects a secondary HDMI monitor (`webview.screens`) and opens `/display`
  fullscreen on it when connected.
- Falls back gracefully to the system browser if WebView2 / pywebview is unavailable.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("sangeetham.launcher")


def _resolve_runtime_paths() -> Path:
    if getattr(sys, "frozen", False):
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            data_dir = Path(local_app) / "Sangeetham" / "data"
        else:
            data_dir = Path(sys.executable).resolve().parent / "data"
        os.environ.setdefault("SANGEETHAM_DATA_DIR", str(data_dir))
        os.environ.setdefault("SANGEETHAM_DB_PATH", str(data_dir / "sangeetham.db"))
        return data_dir
    backend_dir = Path(__file__).resolve().parent
    return backend_dir / "data"


def _wait_for_server(port: int, timeout_sec: float = 12.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    health_url = f"http://127.0.0.1:{port}/api/v1/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=0.5):
                return True
        except Exception:
            time.sleep(0.2)
    return False


def _start_backend(host: str, port: int) -> None:
    import uvicorn
    from app.main import app

    uvicorn.run(app, host=host, port=port, log_level="warning", log_config=None)


def main() -> None:
    data_dir = _resolve_runtime_paths()
    data_dir.mkdir(parents=True, exist_ok=True)

    port = int(os.environ.get("SANGEETHAM_PORT", "8000"))
    host = os.environ.get("SANGEETHAM_HOST", "0.0.0.0")
    operator_url = f"http://127.0.0.1:{port}/operator"
    display_url = f"http://127.0.0.1:{port}/display"

    if not _wait_for_server(port, timeout_sec=0.6):
        server_thread = threading.Thread(
            target=_start_backend, args=(host, port), daemon=True
        )
        server_thread.start()
        _wait_for_server(port, timeout_sec=15.0)

    try:
        import webview

        screens = getattr(webview, "screens", []) or []
        webview.create_window(
            title="Sangeetham — Tamil Lyrics & Scripture Sync",
            url=operator_url,
            width=1380,
            height=840,
            min_size=(980, 620),
            background_color="#1b1d22",
            frameless=True,
            easy_drag=False,
            text_select=True,
        )

        if len(screens) >= 2:
            hdmi = screens[1]
            webview.create_window(
                title="Sangeetham HDMI Display",
                url=display_url,
                x=hdmi.x,
                y=hdmi.y,
                width=hdmi.width,
                height=hdmi.height,
                fullscreen=True,
                frameless=True,
                background_color="#000000",
            )

        webview.start(gui="edgechromium")
    except Exception as exc:
        logger.warning("WebView2 unavailable (%s); falling back to default browser.", exc)
        webbrowser.open(operator_url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
