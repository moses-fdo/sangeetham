"""
Standalone FastAPI/Uvicorn sidecar entry point for the Sangeetham Tauri desktop shell.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path


def _configure_paths_and_streams() -> Path:
    if getattr(sys, "frozen", False):
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            data_dir = Path(local_app) / "Sangeetham" / "data"
        else:
            data_dir = Path(sys.executable).resolve().parent / "data"
        data_dir = Path(os.environ.get("SANGEETHAM_DATA_DIR", str(data_dir)))
        data_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("SANGEETHAM_DATA_DIR", str(data_dir))
        os.environ.setdefault("SANGEETHAM_DB_PATH", str(data_dir / "sangeetham.db"))

        # In --noconsole Windows builds, stdout/stderr are None, which breaks uvicorn formatters.
        if sys.stdout is None or sys.stderr is None:
            log_file = (data_dir / "sidecar.log").open("a", encoding="utf-8", buffering=1)
            if sys.stdout is None:
                sys.stdout = log_file
            if sys.stderr is None:
                sys.stderr = log_file
        return data_dir

    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def main() -> None:
    data_dir = _configure_paths_and_streams()
    try:
        import uvicorn
        from app.main import app

        host = os.environ.get("SANGEETHAM_HOST", "0.0.0.0")
        port = int(os.environ.get("SANGEETHAM_PORT", "8000"))
        uvicorn.run(app, host=host, port=port, log_level="warning", log_config=None)
    except Exception:
        try:
            with (data_dir / "sidecar.log").open("a", encoding="utf-8") as f:
                f.write("\n--- Sidecar startup error ---\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
