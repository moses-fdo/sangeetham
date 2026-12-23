from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import get_connection, init_db  # noqa: E402
from app.state import SessionManager  # noqa: E402


def test_session_manager_snapshot_and_pairing(tmp_path: Path) -> None:
    conn = get_connection(tmp_path / "state.db")
    init_db(conn)
    mgr = SessionManager(conn)
    snap = mgr.build_snapshot()
    assert isinstance(snap, dict)
    info = mgr.get_pairing_info()
    assert "session_code" in info or "code" in info
    conn.close()
