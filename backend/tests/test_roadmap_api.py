from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import backgrounds, db, main  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_sangeetham.db"
    conn = db.get_connection(test_db)
    db.init_db(conn)
    monkeypatch.setattr(main, "_conn", conn)
    monkeypatch.setattr(main, "_session", None)
    monkeypatch.setattr(main, "_aligner", None)
    monkeypatch.setattr(main, "_audio_engine", None)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    conn.close()


def test_security_headers_and_seo_meta(client: TestClient) -> None:
    r = client.get("/operator")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "SAMEORIGIN"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert 'property="og:title"' in r.text
    assert 'rel="canonical"' in r.text
    assert "roadmap-a11y.css" in r.text
    assert "sangeetham-skip-link" in r.text
    assert "sangeetham-live-region" in r.text


def test_standardized_http_error(client: TestClient) -> None:
    r = client.get("/api/v1/backgrounds/photos/does-not-exist.png")
    assert r.status_code == 404
    data = r.json()
    assert data["ok"] is False
    assert data["error"]["code"] == "background_not_found"
    assert data["detail"] == "background_not_found"


def test_background_recommended_sizes_and_metadata(client: TestClient, tmp_path: Path) -> None:
    r = client.get("/api/v1/backgrounds/recommended-sizes")
    assert r.status_code == 200
    assert len(r.json()["recommended"]) >= 2

    img_path = tmp_path / "sample.png"
    img = Image.new("RGB", (800, 600), color=(20, 40, 80))
    img.save(img_path, format="PNG")

    ok, err = backgrounds.validate_background_image(img_path)
    assert ok is True and err is None

    meta = backgrounds.get_image_metadata(img_path)
    assert meta["width"] == 800
    assert meta["height"] == 600
    assert meta["format"] == "png"

    opt_bytes, media_type = backgrounds.optimize_background_image(
        img_path, max_width=400, max_height=300, fmt="webp"
    )
    assert media_type == "image/webp"
    with Image.open(io.BytesIO(opt_bytes)) as out_img:
        assert out_img.size[0] <= 400 and out_img.size[1] <= 300


def test_export_import_settings_and_db(client: TestClient) -> None:
    r = client.post(
        "/api/v1/settings",
        json={"display_text_color_override": "#FFFFFF", "local_analytics_enabled": "false"},
    )
    assert r.status_code == 200

    exp = client.get("/api/v1/admin/export-settings")
    assert exp.status_code == 200
    payload = exp.json()
    assert payload["settings"]["display_text_color_override"] == "#FFFFFF"
    assert "sarvam_api_key" not in payload["settings"]

    imp = client.post("/api/v1/admin/import-settings", json=payload)
    assert imp.status_code == 200
    assert imp.json()["imported_settings"] >= 2

    db_resp = client.get("/api/v1/admin/export-db")
    assert db_resp.status_code == 200
    assert db_resp.headers["content-type"].startswith("application/x-sqlite3")
    assert db_resp.content[:15] == b"SQLite format 3"


def test_local_opt_in_analytics_events(client: TestClient) -> None:
    # Disabled by default
    r1 = client.post("/api/v1/events", json={"event": "song_play", "payload": {"id": "s1"}})
    assert r1.status_code == 200
    assert r1.json()["recorded"] is False

    # Enable opt-in local analytics
    client.post("/api/v1/settings", json={"local_analytics_enabled": "true"})
    r2 = client.post("/api/v1/events", json={"event": "song_play", "payload": {"id": "s1"}})
    assert r2.status_code == 200
    assert r2.json()["recorded"] is True

    listing = client.get("/api/v1/events").json()
    assert listing["enabled"] is True
    assert len(listing["events"]) == 1
    assert listing["events"][0]["event_name"] == "song_play"


def test_delete_all_data_requires_confirmation(client: TestClient) -> None:
    bad = client.post("/api/v1/admin/delete-all-data", json={"confirm": "NO"})
    assert bad.status_code == 400
    assert bad.json()["ok"] is False

    good = client.post("/api/v1/admin/delete-all-data", json={"confirm": "DELETE_ALL_DATA"})
    assert good.status_code == 200
    assert good.json()["deleted"] is True
