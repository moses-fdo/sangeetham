from __future__ import annotations

import asyncio

from app import main as app_main
from app.db import get_connection, init_db
from app.seed import seed_database
from app.state import SessionManager


def test_pairing_rate_limiter_blocks_after_repeated_failures() -> None:
    ip = "192.0.2.99"
    app_main._PAIRING_FAILURES.pop(ip, None)
    try:
        for _ in range(app_main._PAIRING_MAX_FAILS):
            ok, status = app_main._verify_pairing_code(ip, "WRONG!")
            assert not ok
            assert status == 403
        ok, status = app_main._verify_pairing_code(ip, "WRONG!")
        assert not ok
        assert status == 429
    finally:
        app_main._PAIRING_FAILURES.pop(ip, None)


def test_set_listening_invokes_toggle_provider(tmp_path) -> None:
    conn = get_connection(tmp_path / "test.db")
    init_db(conn)
    seed_database(conn)
    session = SessionManager(conn)
    calls: list[bool] = []
    session.listening_toggle_provider = lambda enable: (calls.append(enable), (True, None))[1]

    ok, err = session.handle_command("remote", "set_listening", {"listening": True})
    assert ok and err is None
    assert session.listening is True
    assert calls == [True]

    ok, err = session.handle_command("remote", "set_listening", {"listening": False})
    assert ok and err is None
    assert session.listening is False
    assert calls == [True, False]
    conn.close()


def test_broadcast_snapshot_hides_pairing_from_non_operator(tmp_path) -> None:
    conn = get_connection(tmp_path / "test.db")
    init_db(conn)
    seed_database(conn)
    session = SessionManager(conn)

    sent: dict[str, dict] = {}

    class DummyWS:
        def __init__(self, key: str) -> None:
            self.key = key

        async def send_json(self, data: dict) -> None:
            sent[self.key] = data

    session.clients[DummyWS("op")] = "operator"  # type: ignore[index]
    session.clients[DummyWS("rem")] = "remote"  # type: ignore[index]
    session.clients[DummyWS("disp")] = "display"  # type: ignore[index]

    asyncio.run(session.broadcast_snapshot())
    assert "pairing" in sent["op"]
    assert "pairing" not in sent["rem"]
    assert "pairing" not in sent["disp"]
    conn.close()
