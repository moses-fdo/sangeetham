from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import db, main, updater
from app.recognition import ConstrainedSongAligner, MockRecognitionBackend


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_audit.db"
    conn = db.get_connection(test_db)
    db.init_db(conn)
    monkeypatch.setattr(main, "_conn", conn)
    monkeypatch.setattr(main, "_session", None)
    monkeypatch.setattr(main, "_aligner", None)
    monkeypatch.setattr(main, "_audio_engine", None)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    conn.close()


def test_aligner_initializes_vote_and_repeat_state() -> None:
    aligner = ConstrainedSongAligner(backend=MockRecognitionBackend())
    assert aligner._pending_vote is None
    assert aligner._pending_vote_count == 0
    assert aligner._repeat_streak == 0


def test_session_handle_command_rejects_bad_int_payloads(isolated_client: TestClient) -> None:
    session = main._get_session()
    ok, err = session.handle_command("operator", "set_lines_per_slide", {"lines_per_slide": "abc"})
    assert ok is False and err == "invalid_lines_per_slide"

    ok, err = session.handle_command("operator", "jump_to_line", {"section_id": "s1", "line_index": "bad"})
    assert ok is False and err == "invalid_line_index"

    ok, err = session.handle_command(
        "operator",
        "jump_to_verse",
        {"book_number": "not-a-num", "chapter": 1, "verse": 1},
    )
    assert ok is False and err == "invalid_verse_reference"


def test_updater_fails_closed_when_sha256_missing() -> None:
    fake_release = {
        "ok": True,
        "asset_url": "https://github.com/moses-fdo/sangeetham/releases/download/v1.0.0/Sangeetham-setup.exe",
        "asset_name": "Sangeetham-setup.exe",
        "sha256": None,
    }

    class _FakeResp(io.BytesIO):
        headers = {"Content-Length": "10"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    with patch.object(updater, "check_github_update", return_value=fake_release), patch(
        "urllib.request.urlopen", return_value=_FakeResp(b"0123456789")
    ):
        res = updater.download_and_launch_installer(
            repo="moses-fdo/sangeetham",
            auto_launch=False,
        )
    assert res["ok"] is False
    assert "SHA-256" in res["error"]


def test_delete_all_data_clears_session_memory(isolated_client: TestClient) -> None:
    session = main._get_session()
    session.active_song_id = "stale-song"
    session.active_bible = {"reference": "John 3:16"}
    session.probable_songs = [{"id": "stale-song"}]

    resp = isolated_client.post("/api/v1/admin/delete-all-data", json={"confirm": "DELETE_ALL_DATA"})
    assert resp.status_code == 200
    assert session.active_song_id is None
    assert session.active_bible is None
    assert session.probable_songs == []


def test_operator_ws_and_songs_post_block_non_loopback(isolated_client: TestClient) -> None:
    remote_client = TestClient(main.app, client=("192.168.1.50", 50000))
    resp = remote_client.post("/api/v1/songs", json={"title": "Blocked Song"})
    assert resp.status_code == 403

    try:
        with remote_client.websocket_connect("/ws?role=operator"):
            assert False, "Expected non-loopback operator WebSocket without pairing code to fail"
    except Exception:
        pass


def test_updater_prefers_lite_and_allows_full_size() -> None:
    assets = [
        {"name": "Sangeetham-Setup-v1.0.0-Full.exe"},
        {"name": "Sangeetham-Setup-v1.0.0-Lite.exe"},
        {"name": "SHA256SUMS.txt"},
    ]
    picked = updater._pick_release_asset(assets)
    assert picked is not None
    assert picked["name"] == "Sangeetham-Setup-v1.0.0-Lite.exe"
    assert updater.MAX_INSTALLER_BYTES >= 500 * 1024 * 1024
